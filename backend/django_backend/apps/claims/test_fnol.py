from apps.claims.fnol import derive_loss_cause
from apps.claims.models import Claim
from apps.claims.tests import ClaimInputValidationTests, ClaimTestBase


class LossCauseTests(ClaimTestBase):
    def test_loss_cause_follows_lumora_codes(self):
        self.assertEqual(derive_loss_cause('collision', 1, 'AT_FAULT'), 'AF_SINGLE')
        self.assertEqual(derive_loss_cause('collision', 3, 'AT_FAULT'), 'AF_MULTI')
        self.assertEqual(derive_loss_cause('collision', 2, 'NOT_AT_FAULT'), 'NAF')
        self.assertEqual(derive_loss_cause('hail', 1, ''), 'WEATHER')
        self.assertEqual(derive_loss_cause('glass', 1, ''), 'GLASS')
        self.assertEqual(derive_loss_cause('other', 1, ''), '')


class FirstReportApiTests(ClaimTestBase):
    claim_payload = ClaimInputValidationTests.claim_payload

    def us_payload(self, **overrides):
        return self.claim_payload(**{
            'loss_state': 'oh', 'loss_zip': '43215', 'loss_location_type': 'INTERSECTION',
            'fault_indicator': 'NOT_AT_FAULT', 'number_of_vehicles': 2, 'occupants_in_vehicle': 2,
            'operator_listed': True, 'operator_age': 34, 'odometer_at_loss': 48210, 'attorney_represented': False,
            **overrides,
        })

    def test_customer_claim_stores_first_report_details(self):
        # A customer cannot claim to be an agent or attorney: who reported it is set from the caller.
        response = self.as_user(self.customer).post(
            '/api/v1/claims/', self.us_payload(reported_by='ATTORNEY', report_channel='PHONE'), format='json')
        self.assertEqual(response.status_code, 201, response.content)
        claim = Claim.objects.get(claim_number=response.json()['claim_number'])
        self.assertEqual((claim.reported_by, claim.report_channel), ('INSURED', 'WEB'))
        self.assertIsNotNone(claim.reported_at)
        self.assertEqual((claim.loss_state, claim.loss_zip), ('OH', '43215'))
        self.assertEqual(claim.loss_cause, 'NAF')
        self.assertEqual(claim.fault_indicator, 'NOT_AT_FAULT')
        self.assertEqual((claim.operator_age, claim.odometer_at_loss, claim.occupants_in_vehicle), (34, 48210, 2))
        self.assertTrue(claim.operator_listed)
        self.assertEqual(response.json()['loss_state'], 'OH')

    def test_staff_records_who_reported_and_non_collision_is_no_fault(self):
        response = self.as_user(self.admin).post('/api/v1/claims/', self.us_payload(
            incident_type='hail', fault_indicator='', reported_by='AGENT', report_channel='AGENT'), format='json')
        self.assertEqual(response.status_code, 201, response.content)
        claim = Claim.objects.get(claim_number=response.json()['claim_number'])
        self.assertEqual((claim.reported_by, claim.report_channel), ('AGENT', 'AGENT'))
        self.assertEqual((claim.loss_cause, claim.fault_indicator), ('WEATHER', 'NO_FAULT_EVENT'))

    def test_rejects_bad_first_report_values(self):
        client = self.as_user(self.customer)
        for field, value in (('loss_state', 'ZZ'), ('loss_zip', '4321'), ('loss_location_type', 'MOON'),
                             ('operator_age', 9), ('odometer_at_loss', 5_000_000)):
            response = client.post('/api/v1/claims/', self.us_payload(**{field: value}), format='json')
            self.assertEqual(response.status_code, 400, field)
            self.assertIn(field, response.json()['error']['details'])

    def test_fields_stay_optional_for_older_clients(self):
        response = self.as_user(self.customer).post('/api/v1/claims/', self.claim_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.content)
        claim = Claim.objects.get(claim_number=response.json()['claim_number'])
        self.assertEqual(claim.loss_cause, 'AF_SINGLE')
        self.assertEqual(response.json()['vehicle_damage'], {})
        self.assertIsNone(response.json()['reported_damage_estimate'])

    def test_collision_damage_is_saved_and_priced_on_the_server(self):
        damage = {
            'front_bumper': 'moderate', 'left_headlight': 'severe',
            'left_rear_door': 'moderate', 'right_rear_door': 'severe', 'other': 'minor',
        }
        client = self.as_user(self.customer)
        response = client.post('/api/v1/claims/', self.us_payload(
            vehicle_damage=damage, reported_damage_estimate={'total': 1}), format='json')
        self.assertEqual(response.status_code, 201, response.content)
        claim = Claim.objects.get(pk=response.json()['id'])
        self.assertEqual(claim.vehicle_damage, damage)

        estimate = {
            'total': 3429,
            'line_items': [
                {'part': 'front_bumper', 'severity': 'moderate', 'cost': 531},
                {'part': 'left_headlight', 'severity': 'severe', 'cost': 698},
                {'part': 'left_rear_door', 'severity': 'moderate', 'cost': 825},
                {'part': 'right_rear_door', 'severity': 'severe', 'cost': 1375},
                {'part': 'other', 'severity': 'minor', 'cost': None},
            ],
        }
        for reader in (self.customer, self.admin):
            detail = self.as_user(reader).get(f'/api/v1/claims/{claim.pk}/')
            self.assertEqual(detail.status_code, 200, detail.content)
            self.assertEqual(detail.json()['vehicle_damage'], damage)
            self.assertEqual(detail.json()['reported_damage_estimate'], estimate)
        self.assertEqual(response.json()['reported_damage_estimate'], estimate)

    def test_rejects_invalid_vehicle_damage(self):
        client = self.as_user(self.customer)
        for incident_type, damage in (
            ('collision', {'front_bumper': ''}),
            ('collision', {'front_bumper': 'total_loss'}),
            ('collision', {'bad_part': 'moderate'}),
            ('collision', ['front_bumper']),
            ('theft', {'front_bumper': 'minor'}),
        ):
            with self.subTest(incident_type=incident_type, damage=damage):
                response = client.post('/api/v1/claims/', self.us_payload(
                    incident_type=incident_type, vehicle_damage=damage), format='json')
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn('vehicle_damage', response.json()['error']['details'])
