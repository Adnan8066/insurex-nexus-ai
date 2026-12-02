from django.db import connection
from django.test import TestCase, override_settings

from apps.customers.models import Customer
from apps.claims.tests import make_customer_records
from common.encryption import decrypt, encrypt, reset_cipher


class FieldEncryptionTests(TestCase):
    def tearDown(self):
        reset_cipher()

    def test_license_number_is_stored_encrypted_and_read_back_plain(self):
        user, _, _ = make_customer_records('enccust', 'VINENCRYPT0000001')
        customer = Customer.objects.create(user=user, customer_number='ENC-0001', license_number='OH-SM482915')
        with connection.cursor() as cursor:
            cursor.execute('SELECT license_number FROM customers WHERE id = %s', [customer.pk])
            stored = cursor.fetchone()[0]
        self.assertTrue(stored.startswith('enc1:'))
        self.assertNotIn('482915', stored)
        self.assertEqual(Customer.objects.get(pk=customer.pk).license_number, 'OH-SM482915')

    def test_values_from_before_encryption_still_read(self):
        self.assertEqual(decrypt('OH-PLAIN-123'), 'OH-PLAIN-123')

    def test_old_keys_still_decrypt_after_rotation(self):
        with override_settings(FIELD_ENCRYPTION_KEY='old-secret'):
            reset_cipher()
            token = encrypt('secret value')
        with override_settings(FIELD_ENCRYPTION_KEY='new-secret,old-secret'):
            reset_cipher()
            self.assertEqual(decrypt(token), 'secret value')
