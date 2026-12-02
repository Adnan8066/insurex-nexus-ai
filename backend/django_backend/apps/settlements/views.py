from decimal import Decimal
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (
    Settlement, SettlementTimeline, SettlementPayment,
    SettlementStatus, PaymentStatus,
)
from .serializers import (
    SettlementSerializer, SettlementCreateSerializer, SettlementUpdateSerializer,
    SettlementApproveSerializer, SettlementPaySerializer,
    SettlementTimelineSerializer, SettlementPaymentSerializer
)
from apps.claims.models import ClaimStatus, ClaimStatusHistory, ClaimTimeline
from common.permissions import IsEmployee
from apps.auditlog.context import AuditActorViewSetMixin

READ_ACTIONS = {'list', 'retrieve', 'my_settlements', 'timeline', 'payments', 'by_claim'}
EDITABLE_STATUSES = (SettlementStatus.CALCULATED, SettlementStatus.UNDER_REVIEW)


def money(value):
    return '${:,.2f}'.format(value)


def employee_approval_limit():
    """Largest settlement an employee may approve; larger ones need an administrator."""
    return Decimal(str(getattr(settings, 'SETTLEMENT_EMPLOYEE_APPROVAL_LIMIT', '10000')))


def notify(settlement, kind, title, message):
    from apps.notifications.services import create_in_app_notification
    create_in_app_notification(
        settlement.customer, kind, title, message,
        link='/settlements', related_object_type='settlement', related_object_id=settlement.id,
    )


class SettlementViewSet(AuditActorViewSetMixin, viewsets.ModelViewSet):
    """Settlements are prepared, approved and paid by employees and administrators only.

    Controls: the approver is never the person who prepared the settlement; employees approve up to
    SETTLEMENT_EMPLOYEE_APPROVAL_LIMIT; amounts are calculated, not typed in; nothing changes after
    approval; settlements and payments are never deleted (reject instead); state changes lock the row.
    """
    queryset = Settlement.objects.select_related(
        'claim', 'customer', 'created_by', 'approved_by', 'paid_by'
    ).prefetch_related('timeline', 'payments').all()
    serializer_class = SettlementSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'put', 'head', 'options']
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'payment_status', 'payment_method']
    search_fields = ['settlement_number', 'claim__claim_number', 'customer__email']
    ordering_fields = ['created_at', 'approved_at', 'paid_at']
    ordering = ['-created_at']

    def get_permissions(self):
        if self.action in READ_ACTIONS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsEmployee()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_staff_member:
            return queryset
        return queryset.filter(customer=self.request.user)

    def get_serializer_class(self):
        if self.action == 'create':
            return SettlementCreateSerializer
        if self.action in ['update', 'partial_update']:
            return SettlementUpdateSerializer
        return SettlementSerializer

    def _locked(self):
        """The settlement (permission-checked) re-read under a row lock; call inside transaction.atomic()."""
        settlement = self.get_object()
        return Settlement.objects.select_for_update().select_related('claim', 'customer').get(pk=settlement.pk)

    @staticmethod
    def _payout_fields(claim, estimated_amount):
        from .services.payout import calculate_payout_for_claim
        payout = calculate_payout_for_claim(claim, estimated_amount)
        return {
            'deductible': payout.deductible,
            'approved_amount': payout.payout,
            'depreciation_amount': Decimal('0'),
            'asset_age_years': payout.asset_age_years,
            'zero_depreciation_applied': False,
            'payout_calculation': payout.as_dict(),
        }

    def perform_create(self, serializer):
        claim = serializer.validated_data['claim']
        settlement = serializer.save(
            settlement_number=f"SET-{uuid.uuid4().hex[:8].upper()}",
            customer=claim.customer,
            created_by=self.request.user,
            **self._payout_fields(claim, serializer.validated_data['estimated_amount']),
        )
        SettlementTimeline.objects.create(
            settlement=settlement,
            status=settlement.status,
            title='Settlement Calculated',
            description=(f'Settlement calculated from an estimate of {money(settlement.estimated_amount)}: '
                         f'payout {money(settlement.approved_amount)} after a {money(settlement.deductible)} deductible.'),
            user=self.request.user,
            metadata={'estimated_amount': str(settlement.estimated_amount), 'calculation': settlement.payout_calculation},
        )
        notify(settlement, 'settlement', 'Settlement prepared',
               f'A settlement record for claim {settlement.claim.claim_number} is ready for review.')

    def perform_update(self, serializer):
        with transaction.atomic():
            settlement = self._locked()
            if settlement.status not in EDITABLE_STATUSES:
                raise PermissionDenied('A settlement cannot be changed after it is approved, rejected or paid.')
            changes = dict(serializer.validated_data)
            if 'estimated_amount' in changes:
                changes.update(self._payout_fields(settlement.claim, changes['estimated_amount']))
            for field, value in changes.items():
                setattr(settlement, field, value)
            settlement.save()
            SettlementTimeline.objects.create(
                settlement=settlement, status=settlement.status, title='Settlement Updated',
                description='Settlement details updated before approval.', user=self.request.user,
                metadata={'fields': sorted(serializer.validated_data)},
            )
            serializer.instance = settlement

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        serializer = SettlementApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        amount = serializer.validated_data['approved_amount']
        notes = serializer.validated_data.get('notes', '').strip()
        with transaction.atomic():
            settlement = self._locked()
            if settlement.status not in EDITABLE_STATUSES:
                return Response({'detail': 'Only calculated settlements can be approved.'}, status=status.HTTP_409_CONFLICT)
            if settlement.created_by_id == request.user.id:
                return Response({'detail': 'The person who prepared a settlement cannot approve it. '
                                           'Ask another employee or an administrator.'},
                                status=status.HTTP_403_FORBIDDEN)
            calculated = Decimal(str((settlement.payout_calculation or {}).get('payout', settlement.approved_amount)))
            is_admin = request.user.role == 'admin'
            if amount > calculated and not (is_admin and notes):
                return Response({'detail': f'The approved amount is above the calculated payout of {money(calculated)}. '
                                           'Only an administrator can approve more, with a written reason.'},
                                status=status.HTTP_403_FORBIDDEN)
            limit = employee_approval_limit()
            if amount > limit and not is_admin:
                return Response({'detail': f'Settlements above {money(limit)} need an administrator to approve them.'},
                                status=status.HTTP_403_FORBIDDEN)
            settlement.approved_amount = amount
            settlement.status = SettlementStatus.APPROVED
            settlement.approved_by = request.user
            settlement.approved_at = timezone.now()
            if notes:
                settlement.notes = notes
            settlement.save(update_fields=['approved_amount', 'status', 'approved_by', 'approved_at', 'notes', 'updated_at'])
            SettlementTimeline.objects.create(
                settlement=settlement,
                status=settlement.status,
                title='Settlement Approved',
                description=f'Settlement approved for amount: {money(settlement.approved_amount)}',
                user=request.user,
                metadata={'approved_amount': str(settlement.approved_amount), 'calculated_payout': str(calculated)},
            )
            claim = settlement.claim
            if claim.status == ClaimStatus.APPROVED:
                claim.status = ClaimStatus.REPAIR_SETTLEMENT
                claim.save(update_fields=['status', 'updated_at'])
                ClaimStatusHistory.objects.create(
                    claim=claim,
                    from_status=ClaimStatus.APPROVED,
                    to_status=ClaimStatus.REPAIR_SETTLEMENT,
                    reason=f'Settlement {settlement.settlement_number} approved.',
                    changed_by=request.user,
                    metadata={'settlement_id': settlement.id},
                )
                ClaimTimeline.objects.create(
                    claim=claim,
                    status=ClaimStatus.REPAIR_SETTLEMENT,
                    title='Settlement Approved',
                    description=f'Settlement {settlement.settlement_number} approved for {money(settlement.approved_amount)}.',
                    user=request.user,
                    metadata={'settlement_id': settlement.id},
                )
        notify(settlement, 'settlement', 'Settlement approved', f'Settlement {settlement.settlement_number} was approved.')
        return Response(SettlementSerializer(settlement, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        with transaction.atomic():
            settlement = self._locked()
            if settlement.status not in EDITABLE_STATUSES:
                return Response({'detail': 'Only calculated settlements can be rejected.'}, status=status.HTTP_409_CONFLICT)
            settlement.status = SettlementStatus.REJECTED
            settlement.notes = request.data.get('notes', settlement.notes)
            settlement.save(update_fields=['status', 'notes', 'updated_at'])
            SettlementTimeline.objects.create(
                settlement=settlement, status=settlement.status, title='Settlement Rejected',
                description=settlement.notes or 'Settlement rejected', user=request.user,
            )
        notify(settlement, 'settlement', 'Settlement declined', f'Settlement {settlement.settlement_number} was declined.')
        return Response(SettlementSerializer(settlement, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='pay')
    def pay(self, request, pk=None):
        serializer = SettlementPaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            settlement = self._locked()
            if settlement.status != SettlementStatus.APPROVED:
                return Response({'detail': 'Settlement must be approved before payment.'}, status=status.HTTP_400_BAD_REQUEST)
            if settlement.payment_status in (PaymentStatus.PROCESSING, PaymentStatus.COMPLETED):
                return Response({'detail': 'A payout is already in progress or completed for this settlement.'},
                                status=status.HTTP_409_CONFLICT)
            payment = SettlementPayment.objects.create(
                settlement=settlement,
                payment_number=f"PAY-{uuid.uuid4().hex[:8].upper()}",
                amount=settlement.approved_amount,
                payment_method=serializer.validated_data['payment_method'],
                payment_reference=serializer.validated_data.get('payment_reference', ''),
                status=PaymentStatus.PROCESSING,
                initiated_by=request.user,
            )
            settlement.payment_status = PaymentStatus.PROCESSING
            settlement.payment_method = payment.payment_method
            settlement.payment_reference = payment.payment_reference
            settlement.save(update_fields=['payment_status', 'payment_method', 'payment_reference', 'updated_at'])
            SettlementTimeline.objects.create(
                settlement=settlement, status=settlement.status, title='Payment Initiated',
                description=f'Payment of {money(payment.amount)} initiated via {payment.payment_method}',
                user=request.user, metadata={'payment_number': payment.payment_number},
            )
        notify(settlement, 'payment', 'Payout initiated',
               f'A payout record for settlement {settlement.settlement_number} was initiated. '
               'This does not confirm funds transfer.')
        return Response(SettlementPaymentSerializer(payment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='complete-payment')
    def complete_payment(self, request, pk=None):
        payment_id = request.data.get('payment_id')
        if not payment_id:
            return Response({'detail': 'payment_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            settlement = self._locked()
            if settlement.payment_status != PaymentStatus.PROCESSING:
                return Response({'detail': 'There is no payout in progress for this settlement.'},
                                status=status.HTTP_409_CONFLICT)
            payment = SettlementPayment.objects.select_for_update().filter(settlement=settlement, id=payment_id).first()
            if payment is None:
                return Response({'detail': 'Payment not found.'}, status=status.HTTP_404_NOT_FOUND)
            if payment.status != PaymentStatus.PROCESSING:
                return Response({'detail': 'This payment is not awaiting completion.'}, status=status.HTTP_409_CONFLICT)
            payment.status = PaymentStatus.COMPLETED
            payment.processed_by = request.user
            payment.processed_at = timezone.now()
            payment.save(update_fields=['status', 'processed_by', 'processed_at'])
            settlement.payment_status = PaymentStatus.COMPLETED
            settlement.status = SettlementStatus.PAID
            settlement.paid_by = request.user
            settlement.paid_at = timezone.now()
            settlement.save(update_fields=['payment_status', 'status', 'paid_by', 'paid_at', 'updated_at'])
            SettlementTimeline.objects.create(
                settlement=settlement, status=settlement.status, title='Payment Completed',
                description=f'Payment of {money(payment.amount)} completed successfully',
                user=request.user, metadata={'payment_number': payment.payment_number},
            )
        notify(settlement, 'payment', 'Payout marked complete',
               f'Payment {payment.payment_number} for settlement {settlement.settlement_number} '
               'was marked complete by staff.')
        return Response(SettlementSerializer(settlement, context={'request': request}).data)

    @action(detail=True, methods=['get'], url_path='timeline')
    def timeline(self, request, pk=None):
        settlement = self.get_object()
        return Response(SettlementTimelineSerializer(settlement.timeline.all(), many=True).data)

    @action(detail=True, methods=['get'], url_path='payments')
    def payments(self, request, pk=None):
        settlement = self.get_object()
        return Response(SettlementPaymentSerializer(settlement.payments.all(), many=True).data)

    @action(detail=False, methods=['get'], url_path='my-settlements')
    def my_settlements(self, request):
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    @action(detail=False, methods=['get'], url_path=r'by-claim/(?P<claim_id>\d+)')
    def by_claim(self, request, claim_id=None):
        settlement = self.get_queryset().filter(claim_id=claim_id).first()
        if settlement is None:
            return Response({'detail': 'No settlement found for this claim.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(self.get_serializer(settlement).data)
