import json
from pathlib import Path

from django.test import TestCase, override_settings

import ml_service


class ModelApprovalTests(TestCase):
    """Production serves only model files whose fingerprint is in the approved manifest."""

    def setUp(self):
        self.manifest_path = Path(ml_service.MODELS_DIR) / 'mlops_manifest.json'
        self.manifest = json.loads(self.manifest_path.read_text(encoding='utf-8'))
        self._reset()

    def tearDown(self):
        self._reset()

    @staticmethod
    def _reset():
        ml_service._model_mtimes.clear()
        ml_service._model_load_errors.clear()

    @override_settings(ML_REQUIRE_APPROVED_MODELS=True)
    def test_approved_models_load(self):
        self.assertIn('lumora_fraud.joblib', self.manifest['approved_models'])
        self.assertIsNotNone(ml_service.load_models()['lumora_fraud'])

    @override_settings(ML_REQUIRE_APPROVED_MODELS=True)
    def test_unapproved_model_is_refused(self):
        path = Path(ml_service.MODELS_DIR) / 'lumora_fraud.joblib'
        with self.settings(), self._patched_manifest(lumora_fraud='0' * 64):
            models = ml_service.load_models()
        self.assertIsNone(models['lumora_fraud'])
        self.assertIn('quality gates', ml_service._model_load_errors['lumora_fraud'])
        self.assertTrue(path.is_file())

    def _patched_manifest(self, **overrides):
        from unittest import mock
        approved = {**self.manifest['approved_models'], **{f'{k}.joblib': v for k, v in overrides.items()}}
        original_open = open

        def fake_open(file, *args, **kwargs):
            if str(file).endswith('mlops_manifest.json'):
                import io
                return io.StringIO(json.dumps({'approved_models': approved}))
            return original_open(file, *args, **kwargs)
        return mock.patch('builtins.open', side_effect=fake_open)
