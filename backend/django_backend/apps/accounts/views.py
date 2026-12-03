from rest_framework import status, viewsets
from apps.auditlog.signals import record_auth_event
from .security import (
    clear_login_failures, client_ip, hash_token, login_locked, record_login_failure, revoke_all_sessions,
)
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenRefreshView
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
import secrets
import logging

from .models import Role
from .serializers import (
    UserSerializer, UserRegistrationSerializer, UserLoginSerializer, AdminUserCreateSerializer,
    PasswordChangeSerializer, PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer, UserUpdateSerializer,
    LogoutRequestSerializer,
    CustomerCodeRequestSerializer, CustomerCodeVerifySerializer,
)
from . import login_codes
from common.permissions import IsAdmin
from .account_removal import MANAGED_ROLES, account_history_records, deactivate_account, describe_history

User = get_user_model()
logger = logging.getLogger(__name__)


class AuthViewSet(viewsets.GenericViewSet):
    permission_classes = [AllowAny]
    serializer_class = UserSerializer
    
    # Brute-force protection for anonymous credential endpoints (rates in
    # REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']; keyed by client IP).
    THROTTLE_SCOPES = {
        'login': 'login',
        'customer_request_code': 'login_code',
        'customer_verify_code': 'login',
        'customer_password_login': 'login',
        'forgot_password': 'password_reset',
        'reset_password': 'password_reset',
        'register': 'register',
    }

    def get_throttles(self):
        scope = self.THROTTLE_SCOPES.get(self.action)
        if not scope:
            return []
        self.throttle_scope = scope
        return [ScopedRateThrottle()]

    def get_serializer_class(self):
        if self.action == 'register':
            return UserRegistrationSerializer
        elif self.action in ('login', 'customer_password_login'):
            return UserLoginSerializer
        elif self.action == 'logout':
            return LogoutRequestSerializer
        elif self.action == 'me':
            return UserSerializer
        elif self.action == 'update_profile':
            return UserUpdateSerializer
        elif self.action == 'change_password':
            return PasswordChangeSerializer
        elif self.action == 'forgot_password':
            return PasswordResetRequestSerializer
        elif self.action == 'reset_password':
            return PasswordResetConfirmSerializer
        return UserSerializer
    
    @action(detail=False, methods=['post'])
    def register(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Keep this invariant at the API boundary as defense in depth.
        user = serializer.save(role=Role.CUSTOMER)
        
        refresh = RefreshToken.for_user(user)
        return Response({
            'success': True,
            'data': {
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': UserSerializer(user).data
            }
        }, status=status.HTTP_201_CREATED)
    
    @action(detail=False, methods=['post'], url_path='customer-login/request-code')
    def customer_request_code(self, request):
        """Email a one-time sign-in code to a customer.

        The response is the same whether or not the email has an account, so it can't be used
        to discover customers.
        """
        serializer = CustomerCodeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            login_codes.issue_code(serializer.validated_data['email'])
        except Exception:
            logger.exception('Could not send a customer sign-in code')
            return Response({
                'success': False,
                'error': {'code': 503, 'message': 'We could not send the code right now. Please try again shortly.'},
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({
            'success': True,
            'data': {
                'message': 'If that email belongs to a customer account, a sign-in code is on its way.',
                'expires_in_minutes': login_codes.ttl_minutes(),
            },
        })

    @action(detail=False, methods=['post'], url_path='customer-login/verify-code')
    def customer_verify_code(self, request):
        """Customers sign in with their email and the one-time code sent to it."""
        serializer = CustomerCodeVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = login_codes.verify_code(serializer.validated_data['email'], serializer.validated_data['code'])
        if user is None:
            record_auth_event('login_failed', request, email=serializer.validated_data['email'], method='email_code')
            return Response({
                'success': False,
                'error': {'code': 401, 'message': 'That code is incorrect or has expired. Request a new one.'},
            }, status=status.HTTP_401_UNAUTHORIZED)

        user.last_login_ip = client_ip(request)
        user.is_verified = True
        user.save(update_fields=['last_login_ip', 'is_verified'])
        record_auth_event('login', request, user=user, method='email_code')
        refresh = RefreshToken.for_user(user)
        return Response({
            'success': True,
            'data': {
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': UserSerializer(user).data
            }
        })

    @action(detail=False, methods=['post'], url_path='customer-password-login')
    def customer_password_login(self, request):
        """Customers sign in with their email and password."""
        serializer = UserLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        password = serializer.validated_data['password']
        if login_locked(email):
            return Response({
                'success': False,
                'error': {'code': 429, 'message': 'Too many failed sign-in attempts. Try again in 15 minutes '
                                                  'or reset your password.'},
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)
        user = User.objects.filter(email__iexact=email).first()
        if not user or not user.check_password(password) or user.role != Role.CUSTOMER:
            record_login_failure(email)
            record_auth_event('login_failed', request, email=email)
            return Response({
                'success': False,
                'error': {'code': 401, 'message': 'Invalid credentials'},
            }, status=status.HTTP_401_UNAUTHORIZED)
        if not user.is_active:
            return Response({
                'success': False,
                'error': {'code': 403, 'message': 'Account is disabled'},
            }, status=status.HTTP_403_FORBIDDEN)

        clear_login_failures(email)
        user.last_login_ip = client_ip(request)
        user.save(update_fields=['last_login_ip'])
        record_auth_event('login', request, user=user)
        refresh = RefreshToken.for_user(user)
        return Response({
            'success': True,
            'data': {
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': UserSerializer(user).data,
            },
        })

    @action(detail=False, methods=['post'])
    def login(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        email = serializer.validated_data['email']
        password = serializer.validated_data['password']
        if login_locked(email):
            return Response({
                'success': False,
                'error': {'code': 429, 'message': 'Too many failed sign-in attempts. Try again in 15 minutes '
                                                  'or reset your password.'},
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            record_login_failure(email)
            record_auth_event('login_failed', request, email=email)
            return Response({
                'success': False,
                'error': {'code': 401, 'message': 'Invalid credentials'}
            }, status=status.HTTP_401_UNAUTHORIZED)
        
        if not user.check_password(password) or user.role == Role.CUSTOMER:
            record_login_failure(email)
            record_auth_event('login_failed', request, email=email)
            return Response({
                'success': False,
                'error': {'code': 401, 'message': 'Invalid credentials'}
            }, status=status.HTTP_401_UNAUTHORIZED)
        
        if not user.is_active:
            return Response({
                'success': False,
                'error': {'code': 403, 'message': 'Account is disabled'}
            }, status=status.HTTP_403_FORBIDDEN)
        
        clear_login_failures(email)
        user.last_login_ip = client_ip(request)
        user.save(update_fields=['last_login_ip'])
        record_auth_event('login', request, user=user)
        
        refresh = RefreshToken.for_user(user)
        return Response({
            'success': True,
            'data': {
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': UserSerializer(user).data
            }
        })
    
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated])
    def logout(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refresh_token = serializer.validated_data.get('refresh')
        if refresh_token:
            try:
                token = RefreshToken(refresh_token)
                # Users can only revoke their own sessions.
                if str(token.get('user_id')) == str(request.user.pk):
                    token.blacklist()
            except Exception:
                logger.info('Logout received an invalid or already revoked refresh token.')
        record_auth_event('logout', request, user=request.user)
        return Response({'success': True, 'message': 'Logged out successfully'})
    
    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated], url_path='me')
    def me(self, request):
        serializer = UserSerializer(request.user)
        return Response({'success': True, 'data': serializer.data})

    @action(detail=False, methods=['get', 'patch'], permission_classes=[IsAuthenticated], url_path='profile')
    def profile(self, request):
        if request.method == 'PATCH':
            serializer = UserUpdateSerializer(request.user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response({'success': True, 'data': UserSerializer(request.user).data})
        serializer = UserSerializer(request.user)
        return Response({'success': True, 'data': serializer.data})

    @action(detail=False, methods=['get', 'post'], permission_classes=[IsAuthenticated, IsAdmin])
    def users(self, request):
        if request.method == 'GET':
            users = User.objects.filter(role__in=MANAGED_ROLES).order_by('-date_joined')
            return Response({
                'success': True,
                'data': {'users': UserSerializer(users, many=True).data},
            })

        serializer = AdminUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        if user.role == Role.EMPLOYEE:
            # Work that arrived while no employee was available goes to the new hire.
            try:
                from apps.assessments.assignment import assign_waiting_work
                assign_waiting_work()
            except Exception:
                logger.exception('Handing waiting work to new employee %s failed', user.email)
        return Response({
            'success': True,
            'data': {'user': UserSerializer(user).data},
        }, status=status.HTTP_201_CREATED)

    @action(
        detail=False, methods=['delete'], permission_classes=[IsAuthenticated, IsAdmin],
        url_path=r'users/(?P<user_id>\d+)', url_name='delete-user',
    )
    def delete_user(self, request, user_id=None):
        """Remove a managed account (customer, investigator or insurance employee).

        Accounts with no business history are deleted outright. If a hard delete
        would cascade into, or strip attribution from, policies, claims,
        assessments, investigations, notes or other records, the account is
        deactivated instead so that history stays intact.
        """
        target = User.objects.filter(pk=user_id).first()
        if target is None:
            return Response({'success': False, 'error': {'message': 'Account not found.'}}, status=status.HTTP_404_NOT_FOUND)
        if target.pk == request.user.pk:
            return Response(
                {'success': False, 'error': {'message': "You can't delete your own account."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if target.role not in MANAGED_ROLES or target.is_superuser:
            return Response(
                {'success': False, 'error': {'message': 'Administrator accounts cannot be deleted here.'}},
                status=status.HTTP_403_FORBIDDEN,
            )

        name = target.get_full_name() or target.email
        history = account_history_records(target)
        if not history:
            target.delete()
            logger.info('Admin %s deleted account %s', request.user.email, target.email)
            return Response({
                'success': True,
                'message': f'{name} was deleted.',
                'data': {'action': 'deleted', 'user_id': int(user_id)},
            })

        summary = describe_history(history)
        if not target.is_active:
            return Response({
                'success': False,
                'error': {'message': f'{name} is already deactivated. The account is kept because it is linked to {summary}.'},
                'data': {'action': 'none', 'related_records': history},
            }, status=status.HTTP_409_CONFLICT)

        deactivate_account(target)
        logger.info('Admin %s deactivated account %s (history: %s)', request.user.email, target.email, summary)
        return Response({
            'success': True,
            'message': (
                f'{name} was deactivated instead of deleted because the account is linked to {summary}. '
                'They can no longer sign in, and their history is kept.'
            ),
            'data': {'action': 'deactivated', 'user': UserSerializer(target).data, 'related_records': history},
        })

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated], url_path='support-contacts')
    def support_contacts(self, request):
        contacts = User.objects.filter(
            role__in=[Role.ADMIN, Role.EMPLOYEE],
            is_active=True,
        ).exclude(email='').exclude(
            # Seeded routing demo agents are not real support staff.
            routing_profile__is_demo=True,
        ).exclude(email__iendswith='.invalid').order_by('role', 'last_name', 'first_name', 'email')
        return Response({
            'success': True,
            'data': {
                'contacts': [{
                    'id': contact.pk,
                    'name': contact.get_full_name().strip() or contact.email,
                    'email': contact.email,
                    'role': contact.role,
                    'department': contact.department,
                    'phone': contact.phone,
                } for contact in contacts],
            },
        })
    
    @action(detail=False, methods=['patch'], permission_classes=[IsAuthenticated], url_path='update_profile')
    def update_profile(self, request):
        serializer = UserUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'success': True, 'data': UserSerializer(request.user).data})
    
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated], url_path='change-password')
    def change_password(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        user = request.user
        if not user.check_password(serializer.validated_data['current_password']):
            return Response({
                'success': False,
                'error': {'code': 400, 'message': 'Current password is incorrect'}
            }, status=status.HTTP_400_BAD_REQUEST)
        
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        # Sign out every other device; this one gets fresh tokens.
        revoke_all_sessions(user)
        refresh = RefreshToken.for_user(user)
        return Response({
            'success': True,
            'message': 'Password changed successfully. Other devices were signed out.',
            'data': {'access': str(refresh.access_token), 'refresh': str(refresh)},
        })
    
    @action(detail=False, methods=['post'], url_path='forgot_password')
    def forgot_password(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        email = serializer.validated_data['email']
        try:
            user = User.objects.get(email=email)
            reset_token = secrets.token_urlsafe(32)
            user.password_reset_token = hash_token(reset_token)
            user.password_reset_token_created = timezone.now()
            user.save(update_fields=['password_reset_token', 'password_reset_token_created'])
            
            reset_url = f"{settings.FRONTEND_URL}/forgot-password?token={reset_token}"
            
            send_mail(
                'Password Reset Request',
                f'Click the link to reset your password: {reset_url}',
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=False,
            )
        except User.DoesNotExist:
            pass
        
        return Response({
            'success': True,
            'message': 'If the email exists, a password reset link has been sent.'
        })
    
    @action(detail=False, methods=['post'])
    def reset_password(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        token = serializer.validated_data['token']
        try:
            user = User.objects.get(password_reset_token=hash_token(token))
            if user.password_reset_token_created < timezone.now() - timedelta(hours=1):
                return Response({
                    'success': False,
                    'error': {'code': 400, 'message': 'Reset token has expired'}
                }, status=status.HTTP_400_BAD_REQUEST)
        except User.DoesNotExist:
            return Response({
                'success': False,
                'error': {'code': 400, 'message': 'Invalid reset token'}
            }, status=status.HTTP_400_BAD_REQUEST)
        
        user.set_password(serializer.validated_data['password'])
        user.password_reset_token = None
        user.password_reset_token_created = None
        user.save()
        revoke_all_sessions(user)
        clear_login_failures(user.email)
        
        return Response({'success': True, 'message': 'Password reset successfully'})
    

class CustomTokenRefreshView(TokenRefreshView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            return Response({
                'success': True,
                'data': response.data
            })
        return Response({
            'success': False,
            'error': {'code': response.status_code, 'message': 'Token refresh failed', 'details': response.data}
        }, status=response.status_code)
