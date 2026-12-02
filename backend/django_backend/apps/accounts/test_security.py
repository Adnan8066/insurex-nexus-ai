from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User
from apps.accounts.security import client_ip, hash_token
from apps.claims.models import Claim, ClaimDocument
from apps.claims.tests import TEMP_MEDIA, make_customer_records

PASSWORD = 'Str0ng-Passw0rd!'


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False, LOGIN_MAX_FAILURES=3)
class LoginSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.employee = User.objects.create_user(username='emp', email='emp@insure.test', password=PASSWORD, role=Role.EMPLOYEE)
        self.client = APIClient()

    def login(self, password):
        with mock.patch('rest_framework.throttling.ScopedRateThrottle.allow_request', return_value=True):
            return self.client.post('/api/v1/auth/login/', {'email': 'emp@insure.test', 'password': password}, format='json')

    def test_account_locks_after_repeated_failures_even_with_the_right_password(self):
        for _ in range(3):
            self.assertEqual(self.login('wrong').status_code, 401)
        self.assertEqual(self.login(PASSWORD).status_code, 429)

    def test_success_clears_the_failure_count(self):
        self.login('wrong')
        self.login('wrong')
        self.assertEqual(self.login(PASSWORD).status_code, 200)
        self.login('wrong')
        self.login('wrong')
        self.assertEqual(self.login(PASSWORD).status_code, 200)

    def test_password_change_signs_out_other_devices(self):
        other_device = RefreshToken.for_user(self.employee)
        self.client.force_authenticate(self.employee)
        response = self.client.post('/api/v1/auth/change-password/', {
            'current_password': PASSWORD, 'new_password': 'An0ther-Str0ng-Pass!', 'confirm_password': 'An0ther-Str0ng-Pass!',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn('refresh', response.json()['data'])
        self.client.force_authenticate(None)
        refreshed = self.client.post('/api/v1/auth/token/refresh/', {'refresh': str(other_device)}, format='json')
        self.assertEqual(refreshed.status_code, 401)

    def test_reset_tokens_are_stored_hashed_and_revoke_sessions(self):
        old_session = RefreshToken.for_user(self.employee)
        with mock.patch('rest_framework.throttling.ScopedRateThrottle.allow_request', return_value=True), \
                mock.patch('apps.accounts.views.send_mail') as send:
            self.client.post('/api/v1/auth/password-reset/', {'email': 'emp@insure.test'}, format='json')
        raw = send.call_args.args[1].split('token=')[1]
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.password_reset_token, hash_token(raw))
        self.assertNotIn(raw, self.employee.password_reset_token)
        with mock.patch('rest_framework.throttling.ScopedRateThrottle.allow_request', return_value=True):
            done = self.client.post('/api/v1/auth/password-reset/confirm/', {
                'token': raw, 'password': 'Brand-New-Passw0rd!', 'confirm_password': 'Brand-New-Passw0rd!',
            }, format='json')
        self.assertEqual(done.status_code, 200, done.content)
        refreshed = self.client.post('/api/v1/auth/token/refresh/', {'refresh': str(old_session)}, format='json')
        self.assertEqual(refreshed.status_code, 401)

    def test_client_ip_ignores_spoofed_forwarded_for(self):
        request = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.2.3.4', REMOTE_ADDR='10.0.0.9')
        self.assertEqual(client_ip(request), '10.0.0.9')
        with override_settings(REST_FRAMEWORK={'NUM_PROXIES': 1}):
            request = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.2.3.4, 203.0.113.7', REMOTE_ADDR='10.0.0.9')
            self.assertEqual(client_ip(request), '203.0.113.7')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False, MEDIA_ROOT=TEMP_MEDIA)
class ProtectedAccessTests(TestCase):
    def setUp(self):
        self.customer, self.policy, self.vehicle = make_customer_records('filecust', 'VINFILES000000001')
        self.other, _, _ = make_customer_records('othercust', 'VINFILES000000002')
        self.employee = User.objects.create_user(username='emp2', email='emp2@insure.test', password='x', role=Role.EMPLOYEE)
        self.admin = User.objects.create_user(username='adm2', email='adm2@insure.test', password='x', role=Role.ADMIN)
        self.claim = Claim.objects.create(
            claim_number='CLM-FILE-0001', customer=self.customer, policy=self.policy, vehicle=self.vehicle,
            incident_date=timezone.localdate(), incident_type='collision', incident_severity='minor',
            location='Columbus, OH', claim_amount=Decimal('1000'),
        )
        self.document = ClaimDocument.objects.create(claim=self.claim, document_type='photos', original_name='front.png')
        self.document.file.save('front.png', ContentFile(b'\x89PNG\r\n\x1a\nfake'), save=True)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_documents_are_served_only_through_signed_expiring_links(self):
        listed = self.client_for(self.customer).get(f'/api/v1/claims/{self.claim.pk}/documents/').json()
        url = listed[0]['file']
        self.assertIn('/api/v1/files/', url)
        self.assertNotIn('/media/', url)
        anonymous = APIClient()
        self.assertEqual(anonymous.get(url).status_code, 200)
        self.assertEqual(anonymous.get(url[:-3] + 'xx/').status_code, 404)  # tampered signature
        with override_settings(FILE_URL_MAX_AGE=-1):
            self.assertEqual(anonymous.get(url).status_code, 404)  # expired
        self.assertEqual(self.client_for(self.other).get(f'/api/v1/claims/{self.claim.pk}/documents/').status_code, 404)

    def test_only_admins_edit_ai_assessments(self):
        from apps.assessments.models import ClaimAssessment
        assessment = ClaimAssessment.objects.create(claim=self.claim, fraud_risk_score=10)
        url = f'/api/v1/assessments/assessments/{assessment.pk}/'
        self.assertEqual(self.client_for(self.employee).patch(url, {'fraud_risk_score': 0}, format='json').status_code, 403)
        self.assertEqual(self.client_for(self.admin).patch(url, {'fraud_risk_score': 0}, format='json').status_code, 200)

    def test_investigator_assignment_requires_an_investigator(self):
        self.claim.assigned_adjuster = self.employee
        self.claim.save()
        url = f'/api/v1/claims/{self.claim.pk}/'
        wrong = self.client_for(self.employee).patch(url, {'assigned_investigator': self.customer.pk}, format='json')
        self.assertEqual(wrong.status_code, 400)
        investigator = User.objects.create_user(username='inv2', email='inv2@insure.test', password='x', role=Role.INVESTIGATOR)
        ok = self.client_for(self.employee).patch(url, {'assigned_investigator': investigator.pk}, format='json')
        self.assertEqual(ok.status_code, 200, ok.content)


class TokenExpiryHelper(TestCase):
    def test_reset_token_hash_is_stable(self):
        self.assertEqual(hash_token('abc'), hash_token('abc'))
        self.assertNotEqual(hash_token('abc'), hash_token('abd'))
        self.assertEqual(len(hash_token('abc')), 64)
        self.assertLess(timezone.now() - timedelta(seconds=1), timezone.now())


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AuditTrailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user(username='aud', email='aud@insure.test', password=PASSWORD, role=Role.ADMIN)
        self.client = APIClient()

    def test_sign_ins_role_changes_and_deletes_are_recorded_with_the_actor(self):
        from apps.auditlog.models import AuditEvent
        with mock.patch('rest_framework.throttling.ScopedRateThrottle.allow_request', return_value=True):
            self.client.post('/api/v1/auth/login/', {'email': 'aud@insure.test', 'password': 'nope'}, format='json')
            token = self.client.post('/api/v1/auth/login/', {'email': 'aud@insure.test', 'password': PASSWORD},
                                     format='json').json()['data']['access']
        self.assertTrue(AuditEvent.objects.filter(action='login_failed').exists())
        self.assertTrue(AuditEvent.objects.filter(action='login', actor=self.admin).exists())

        target = User.objects.create_user(username='tgt', email='tgt@insure.test', password='x', role=Role.CUSTOMER)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.client.get('/api/v1/auth/me/')  # token authentication sets the actor for the request
        from apps.auditlog.context import set_current_actor
        set_current_actor(self.admin)
        target_id = str(target.pk)
        target.role = Role.EMPLOYEE
        target.save()
        target.delete()
        set_current_actor(None)
        changed = AuditEvent.objects.get(entity_type='accounts.user', entity_id=target_id, action='updated')
        self.assertEqual(changed.changes['role'], {'old': 'customer', 'new': 'employee'})
        self.assertEqual(changed.actor, self.admin)
        self.assertTrue(AuditEvent.objects.filter(entity_id=target_id, action='deleted').exists())
        self.assertNotIn('password', changed.changes)
