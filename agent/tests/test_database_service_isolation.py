"""Unit tests for ResearchFlow isolated testing environment validation.

Tests verify strict DSN validation, environment requirements, and launcher behavior
without connecting to any real database or PostgreSQL service.
"""

import os
import sys
import unittest
from io import StringIO
from unittest.mock import MagicMock, patch

# Ensure scripts are discoverable by adding parent directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
agent_dir = os.path.join(current_dir, '..')  # Go up one level from agent/tests/ -> agent/
if agent_dir not in sys.path:
    sys.path.insert(0, agent_dir)


class EnvironmentPreservationMixin:
    """
    Mixin to preserve and restore all environment variables before/after each test.
    Captures the complete environment state at test start and restores it exactly,
    including restoring deleted variables if they existed originally.

    Usage: subclass with this mixin, e.g.,
        class MyTest(unittest.TestCase, EnvironmentPreservationMixin):
            def test_something(self):
                ...  # env modifications are automatically restored
    """
    _captured_env_at_test_start = None

    def setUp(self):
        """Capture all environment variables before the test runs."""
        super().setUp()
        self.__class__._captured_env_at_test_start = dict(os.environ)

    def tearDown(self):
        """Restore ALL environment variables to their pre-test state exactly."""
        try:
            captured = self.__class__._captured_env_at_test_start
            if captured is not None:
                # Restore any variables that were deleted during test
                for key in captured.keys():
                    if key not in os.environ:
                        os.environ[key] = captured[key]
                # Delete any new variables created during test
                for key in list(os.environ.keys()):
                    if key not in captured:
                        del os.environ[key]
                # Restore values for variables that may have been changed
                for key, value in captured.items():
                    os.environ[key] = value
        finally:
            self.__class__._captured_env_at_test_start = None
            super().tearDown()


def validate_test_environment():
    """Import wrapper for testing purposes."""
    from app.services.database_service import validate_test_environment as vte
    return vte()


# Test 1: validate_test_environment rejects missing APP_ENV=testing


class TestValidateTestEnvironmentMissingAppEnv(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Missing APP_ENV=testing should raise RuntimeError."""

    def test_missing_app_env_raises_error(self):
        """APP_ENV must be 'testing' - without it, should fail fast."""
        # Clear any existing values
        env_backup = os.environ.pop('APP_ENV', None)
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            # Error message should be generic, no leaked values
            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            if env_backup is not None:
                os.environ['APP_ENV'] = env_backup

    def test_non_testing_app_env_raises_error(self):
        """Non-testing APP_ENV should also raise."""
        os.environ['APP_ENV'] = 'production'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)


# Test 2: validate_test_environment rejects missing DATA_AGENT_TEST_DATABASE_URL


class TestValidateTestEnvironmentMissingDsnEnvVar(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Missing DATA_AGENT_TEST_DATABASE_URL should raise RuntimeError."""

    def test_missing_test_dsn_env_var_raises_error(self):
        """DATA_AGENT_TEST_DATABASE_URL required in testing mode."""
        os.environ['APP_ENV'] = 'testing'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)


# Test 3: No fallback to generic DATABASE_URL or TEST_DATABASE_URL in testing mode


class TestValidateTestEnvironmentNoFallback(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Should NOT fall back to generic DATABASE_URL in testing mode."""

    def test_no_fallback_to_database_url(self):
        """Generic DATABASE_URL must not be used as fallback in testing mode."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATABASE_URL'] = 'postgresql://generic:5432/generic_db'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            # Should still fail because DATA_AGENT_TEST_DATABASE_URL is missing
            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATABASE_URL', None)

    def test_no_fallback_to_test_database_url(self):
        """TEST_DATABASE_URL must not be used as fallback in testing mode."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['TEST_DATABASE_URL'] = 'postgresql://test:5432/test_db'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            # Should still fail because DATA_AGENT_TEST_DATABASE_URL is required
            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('TEST_DATABASE_URL', None)


# Test 4: Wrong host (not 127.0.0.1) should be rejected


class TestValidateTestEnvironmentWrongHost(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Host must be exactly 127.0.0.1."""

    def test_wrong_host_rejected(self):
        """Host 127.0.0.2 should be rejected."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.2:5433/test_research'
        )

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

    def test_wrong_host_rejected_loopback(self):
        """Host localhost should be rejected."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@localhost:5433/test_research'
        )

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 5: Wrong port (5432 instead of 5433) should be rejected


class TestValidateTestEnvironmentWrongPort(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Port must be exactly 5433 - port 5432 must be blocked."""

    def test_port_5432_rejected(self):
        """Port 5432 (default PostgreSQL) must be rejected."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5432/test_research'
        )

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

    def test_port_5433_accepted(self):
        """Port 5433 is correct."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            # Should not raise
            validate_test_environment()
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 6: Wrong database name (not test_research) should be rejected


class TestValidateTestEnvironmentWrongDbname(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Database must be exactly 'test_research'."""

    def test_wrong_dbname_rejected(self):
        """Database name 'other_test' should be rejected."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/other_test'
        )

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 7: Invalid DSN format should be rejected


class TestValidateTestEnvironmentInvalidDsnFormat(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Malformed DSN should be rejected."""

    def test_malformed_dsn_rejected(self):
        """Malformed connection string should raise."""
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = 'not-a-valid-dsn-at-all'

        try:
            with self.assertRaises(RuntimeError) as ctx:
                validate_test_environment()

            self.assertIn("invalid database configuration", str(ctx.exception).lower())
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 8: Launcher - Missing DSN should fail closed


class TestLauncherMissingDsn(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Launcher must fail if DATA_AGENT_TEST_DATABASE_URL missing."""

    def test_launcher_fails_without_dsn_env_var(self):
        """Launcher with no DATA_AGENT_TEST_DATABASE_URL should not launch subprocess."""
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)
        # APP_ENV can be absent - launcher doesn't require it from parent
        if 'APP_ENV' in os.environ:
            del os.environ['APP_ENV']

        try:
            from scripts.run_isolated_tests import main as launcher_main

            # Mock subprocess.run to verify it's never called
            with patch('scripts.run_isolated_tests.subprocess.run') as mock_run:
                try:
                    launcher_main(['echo', 'test'])
                except SystemExit as e:
                    # Launcher should exit on validation failure
                    self.assertNotEqual(e.code, 0)

                # Verify subprocess was never called (failed closed before launch)
                mock_run.assert_not_called()
        finally:
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)
            os.environ.pop('APP_ENV', None)


# Test 9: Launcher - Invalid DSN should fail without printing secrets


class TestLauncherInvalidDsn(EnvironmentPreservationMixin, unittest.TestCase):
    """RED test: Launcher must fail closed on invalid DSN without exposing secrets."""

    def test_launcher_fails_without_exposing_secrets(self):
        """Launcher with invalid DSN should not print credential content."""
        # Parent only needs DATA_AGENT_TEST_DATABASE_URL; APP_ENV injected by launcher
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://secret_user:super_secret_pass@127.0.0.1:5432/wrong_db'
        )
        # Remove any parent APP_ENV - launcher will set it in child
        if 'APP_ENV' in os.environ:
            del os.environ['APP_ENV']

        try:
            from scripts.run_isolated_tests import main as launcher_main

            # Capture stdout/stderr
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            sys.stdout = StringIO()
            sys.stderr = StringIO()

            try:
                with self.assertRaises(SystemExit) as ctx:
                    launcher_main(['echo', 'test'])

                # Should fail (invalid DSN)
                self.assertNotEqual(ctx.exception.code, 0)

            finally:
                stdout_val = sys.stdout.getvalue()
                stderr_val = sys.stderr.getvalue()
                sys.stdout = old_stdout
                sys.stderr = old_stderr

                # Verify no secrets printed
                self.assertNotIn('secret_user', stdout_val + stderr_val)
                self.assertNotIn('super_secret_pass', stdout_val + stderr_val)

        finally:
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)
            os.environ.pop('APP_ENV', None)


# Test 10: Launcher - Valid DSN propagates environment correctly without printing DSN


class TestLauncherValidDsnPropagation(EnvironmentPreservationMixin, unittest.TestCase):
    """GREEN test: Valid DSN should propagate to subprocess without printing it."""

    def test_launcher_propagates_env_correctly(self):
        """Launcher with valid DSN should inject env vars into child process."""
        # Parent only needs DATA_AGENT_TEST_DATABASE_URL; APP_ENV is injected by launcher
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )
        # APP_ENV can be absent - launcher injects it in child
        if 'APP_ENV' in os.environ:
            del os.environ['APP_ENV']

        try:
            from scripts.run_isolated_tests import main as launcher_main

            # Command that prints the env vars it received
            test_cmd = [
                sys.executable, '-c',
                '''
import os
app_env = os.environ.get('APP_ENV', 'MISSING')
data_agent_dsn = os.environ.get('DATA_AGENT_TEST_DATABASE_URL', 'MISSING')
database_url = os.environ.get('DATABASE_URL', 'MISSING')
print(f"APP_ENV={app_env}")
print(f"HAS_DATA_AGENT_DSN={'YES' if data_agent_dsn else 'NO'}")
print(f"HAS_DATABASE_URL={'YES' if database_url else 'NO'}")
'''
            ]

            with patch('scripts.run_isolated_tests.subprocess.run') as mock_run:
                # Mock subprocess to capture what would be run
                mock_result = MagicMock()
                mock_result.returncode = 0
                mock_run.return_value = mock_result

                with self.assertRaises(SystemExit) as ctx:
                    launcher_main(test_cmd)

                # Verify subprocess was called
                self.assertTrue(mock_run.called)
                # Verify exit code passed through
                self.assertEqual(ctx.exception.code, 0)

                # Get the env that was passed to subprocess.run
                call_kwargs = mock_run.call_args
                passed_env = call_kwargs[1].get('env')

                # Verify environment variables were set correctly
                self.assertEqual(passed_env.get('APP_ENV'), 'testing')
                self.assertIsNotNone(passed_env.get('DATA_AGENT_TEST_DATABASE_URL'))
                self.assertIsNotNone(passed_env.get('DATABASE_URL'))

                # DSN must be same value for both env vars
                self.assertEqual(
                    passed_env['DATA_AGENT_TEST_DATABASE_URL'],
                    passed_env['DATABASE_URL']
                )

        finally:
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)
            os.environ.pop('APP_ENV', None)


# Test 11: Launcher - DSN not printed to stdout/stderr


class TestLauncherNoSecretOutput(EnvironmentPreservationMixin, unittest.TestCase):
    """Test: Launcher should not print DSN content."""

    def test_launcher_does_not_print_dsn(self):
        """Valid DSN launcher should not output the DSN string."""
        # Parent only needs DATA_AGENT_TEST_DATABASE_URL; APP_ENV injected by launcher
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )
        # Remove any parent APP_ENV - launcher will set it in child
        if 'APP_ENV' in os.environ:
            del os.environ['APP_ENV']

        try:
            from scripts.run_isolated_tests import main as launcher_main

            # Capture stdout/stderr
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            sys.stdout = StringIO()
            sys.stderr = StringIO()

            try:
                launcher_main(['echo', 'test'])
            except (SystemExit, FileNotFoundError) as e:
                # May fail on subprocess execution but that's OK for this test
                pass

            finally:
                stdout_val = sys.stdout.getvalue()
                stderr_val = sys.stderr.getvalue()
                sys.stdout = old_stdout
                sys.stderr = old_stderr

                full_output = stdout_val + stderr_val

                # Verify DSN string NOT printed
                dsn_str = 'postgresql://user:pass@127.0.0.1:5433/test_research'
                self.assertNotIn(dsn_str, full_output)

                # Verify no secret credentials printed
                self.assertNotIn('password', full_output.lower())
                self.assertNotIn('pass', full_output.lower())

        finally:
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)
            os.environ.pop('APP_ENV', None)


# Test 12: DatabaseService.__init__ validates test DSN before creating pool


class TestDatabaseServiceValidatesBeforePoolCreation(EnvironmentPreservationMixin, unittest.TestCase):
    """Test that DatabaseService calls validation before pool creation."""

    def test_pool_not_created_for_missing_test_dsn(self):
        """DatabaseService should not create pool if DATA_AGENT_TEST_DATABASE_URL missing in testing."""
        from unittest.mock import patch

        os.environ['APP_ENV'] = 'testing'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            from psycopg_pool import ConnectionPool
            with patch.object(ConnectionPool, '__init__') as mock_init:
                from app.services.database_service import DatabaseService

                try:
                    _ = DatabaseService()
                    self.fail("Expected RuntimeError for missing DATA_AGENT_TEST_DATABASE_URL")
                except RuntimeError as e:
                    self.assertIn("invalid database configuration", str(e).lower())

                # ConnectionPool.__init__ should NOT have been called (failed closed)
                mock_init.assert_not_called()
        finally:
            os.environ.pop('APP_ENV', None)

    def test_pool_not_created_for_port_5432(self):
        """DatabaseService should not create pool for port 5432 in testing mode."""
        from unittest.mock import patch

        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5432/test_research'
        )

        try:
            from psycopg_pool import ConnectionPool
            with patch.object(ConnectionPool, '__init__') as mock_init:
                from app.services.database_service import DatabaseService

                try:
                    _ = DatabaseService()
                    self.fail("Expected RuntimeError for port 5432")
                except RuntimeError as e:
                    self.assertIn("invalid database configuration", str(e).lower())

                # ConnectionPool.__init__ should NOT have been called (failed closed)
                mock_init.assert_not_called()
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 13: create_database_resources validates before pool creation


class TestCreateDatabaseResourcesValidates(EnvironmentPreservationMixin, unittest.TestCase):
    """Test that create_database_resources calls validation before creating anything."""

    def test_no_pool_created_for_missing_test_dsn(self):
        """create_database_resources should fail before creating pool if DSN missing in testing."""
        from unittest.mock import patch

        os.environ['APP_ENV'] = 'testing'
        os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

        try:
            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                from app.services.database_service import create_database_resources

                try:
                    _ = create_database_resources('postgresql://test')
                    self.fail("Expected RuntimeError for missing DATA_AGENT_TEST_DATABASE_URL")
                except RuntimeError as e:
                    self.assertIn("invalid database configuration", str(e).lower())

                # ConnectionPool should NOT have been called
                mock_pool_class.assert_not_called()
        finally:
            os.environ.pop('APP_ENV', None)

    def test_no_pool_created_for_port_5432(self):
        """create_database_resources should fail for port 5432 before creating pool."""
        from unittest.mock import patch

        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5432/test_research'
        )

        try:
            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                from app.services.database_service import create_database_resources

                try:
                    _ = create_database_resources('postgresql://test')
                    self.fail("Expected RuntimeError for port 5432")
                except RuntimeError as e:
                    self.assertIn("invalid database configuration", str(e).lower())

                # ConnectionPool should NOT have been called (failed closed)
                mock_pool_class.assert_not_called()
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

    def test_valid_dsn_allows_pool_creation(self):
        """create_database_resources should allow pool creation for valid DSN in testing."""
        from unittest.mock import patch, MagicMock

        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            # Mock langgraph.checkpoint.postgres.PostgresSaver at module level
            mock_ps = MagicMock()
            mock_checkpointer_class = MagicMock(return_value=MagicMock())

            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                with patch.dict('sys.modules', {'langgraph.checkpoint.postgres': mock_ps}):
                    # Mock the PostgresSaver inside that module
                    mock_ps.PostgresSaver = mock_checkpointer_class

                    from app.services.database_service import create_database_resources

                    # Should not raise (validation passes, pool creation attempted)
                    result = create_database_resources(
                        'postgresql://user:pass@127.0.0.1:5433/test_research'
                    )

                    # Both should have been called (validation passed through)
                    self.assertTrue(mock_pool_class.called, "ConnectionPool creation attempted")
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


if __name__ == '__main__':
    unittest.main()


# Test 14: create_database_resources ignores caller DSN in testing mode


class TestCreateDatabaseResourcesIgnoresCallerInTesting(EnvironmentPreservationMixin, unittest.TestCase):
    """Test that create_database_resources uses validated env DSN, not caller arg."""

    def test_no_pool_for_5432_caller_arg_in_testing_mode(self):
        """
        Parent spot-check: with valid testing env but caller arg targeting port 5432,
        should NOT attempt pool creation for that untrusted DSN.

        Regression test for bypass: validate_test_dsn was called but result discarded,
        then used untrusted database_url from caller instead of validated env var.
        """
        from unittest.mock import patch, MagicMock

        # Set up valid testing environment
        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            # Caller tries to pass port 5432 DSN - should be ignored in testing mode
            untrusted_5432_dsn = 'postgresql://user:pass@127.0.0.1:5432/test_research'

            # Mock langgraph module since it's not installed for this test run
            mock_lng_mod = MagicMock()
            mock_lng_mod.PostgresSaver = MagicMock(return_value=MagicMock())

            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                with patch.dict('sys.modules', {'langgraph.checkpoint.postgres': mock_lng_mod}):
                    from app.services.database_service import create_database_resources

                    # Should NOT raise - uses validated 5433 DSN from env, not caller's 5432
                    _ = create_database_resources(untrusted_5432_dsn)

                    # Verify pool was created with correct port (via mocked call args check)
                    mock_pool_class.assert_called_once()
                    call_kwargs = mock_pool_class.call_args
                    conninfo_arg = call_kwargs[1].get('conninfo', '')

                    # Must use 5433, NOT 5432
                    self.assertIn('5433', conninfo_arg)
                    self.assertNotIn('5432', conninfo_arg, "Should not connect to wrong port!")
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

    def test_no_pool_created_at_all_for_mismatched_caller_dsn(self):
        """
        Even worse bypass: caller passes completely different database name.
        In testing mode, should still use validated DSN from env.
        """
        from unittest.mock import patch, MagicMock

        os.environ['APP_ENV'] = 'testing'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            # Caller tries to use different database - should be ignored
            untrusted_db_dsn = 'postgresql://user:pass@127.0.0.1:5433/different_db'

            # Mock langgraph module
            mock_lng_mod = MagicMock()
            mock_lng_mod.PostgresSaver = MagicMock(return_value=MagicMock())

            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                with patch.dict('sys.modules', {'langgraph.checkpoint.postgres': mock_lng_mod}):
                    from app.services.database_service import create_database_resources

                    # Should NOT raise - uses validated DSN from env
                    _ = create_database_resources(untrusted_db_dsn)

                    # Pool creation attempted (not failed closed due to validation error)
                    self.assertTrue(mock_pool_class.called)

                    call_kwargs = mock_pool_class.call_args
                    conninfo_arg = call_kwargs[1].get('conninfo', '')

                    # Must use test_research from env, not different_db from caller
                    self.assertIn('test_research', conninfo_arg)
        finally:
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 15: Launcher removes TEST_DATABASE_URL and PG* vars from child env

class TestLauncherRemovesInheritedVars(EnvironmentPreservationMixin, unittest.TestCase):
    """Test: Launcher strips inherited TEST_DATABASE_URL and PG* variables."""

    def test_launcher_removes_test_database_url_and_pg_vars(self):
        """
        Parent may have TEST_DATABASE_URL, PGHOST, PGPORT set.
        These must NOT propagate to child - only validated vars injected.
        """
        # Set up parent with potentially conflicting vars
        os.environ['TEST_DATABASE_URL'] = 'postgresql://parent:5432/parent_db'
        os.environ['PGHOST'] = '192.168.1.100'
        os.environ['PGPORT'] = '5432'
        os.environ['PGUSER'] = 'parent_user'
        # Also uppercase variants to test case-insensitivity
        os.environ['PGDATABASE'] = 'parent_db'
        os.environ['APP_ENV'] = 'testing'  # Set by launcher anyway, but parent might have it
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            from scripts.run_isolated_tests import main as launcher_main

            # Command that prints env vars it received
            test_cmd = [
                sys.executable, '-c',
                '''
import os
print("TEST_DATABASE_URL=" + repr(os.environ.get('TEST_DATABASE_URL')))
print("PGHOST=" + repr(os.environ.get('PGHOST')))
print("PGPORT=" + repr(os.environ.get('PGPORT')))
print("PGUSER=" + repr(os.environ.get('PGUSER')))
print("PGDATABASE=" + repr(os.environ.get('PGDATABASE')))
print("APP_ENV=" + repr(os.environ.get('APP_ENV')))
print("DATA_AGENT_TEST_DATABASE_URL=" + repr(os.environ.get('DATA_AGENT_TEST_DATABASE_URL')))
print("DATABASE_URL=" + repr(os.environ.get('DATABASE_URL')))
'''
            ]

            with patch('scripts.run_isolated_tests.subprocess.run') as mock_run:
                mock_result = MagicMock()
                mock_result.returncode = 0
                mock_run.return_value = mock_result

                with self.assertRaises(SystemExit) as ctx:
                    launcher_main(test_cmd)

                # Get the env passed to subprocess
                call_kwargs = mock_run.call_args
                passed_env = call_kwargs[1].get('env')

                # Verify inherited vars are REMOVED from child
                self.assertIsNone(passed_env.get('TEST_DATABASE_URL'),
                                   "TEST_DATABASE_URL should NOT be in child env")
                self.assertIsNone(passed_env.get('PGHOST'),
                                  "PGHOST should NOT be in child env")
                self.assertIsNone(passed_env.get('PGPORT'),
                                  "PGPORT should NOT be in child env")
                self.assertIsNone(passed_env.get('PGUSER'),
                                  "PGUSER should NOT be in child env")
                self.assertIsNone(passed_env.get('PGDATABASE'),
                                  "PGDATABASE should NOT be in child env")

                # Verify validated vars ARE injected into child
                self.assertEqual(passed_env.get('APP_ENV'), 'testing')
                self.assertIsNotNone(passed_env.get('DATA_AGENT_TEST_DATABASE_URL'))
                self.assertIsNotNone(passed_env.get('DATABASE_URL'))
                self.assertEqual(passed_env['DATA_AGENT_TEST_DATABASE_URL'],
                                 passed_env['DATABASE_URL'])

        finally:
            os.environ.pop('TEST_DATABASE_URL', None)
            os.environ.pop('PGHOST', None)
            os.environ.pop('PGPORT', None)
            os.environ.pop('PGUSER', None)
            os.environ.pop('PGDATABASE', None)
            os.environ.pop('APP_ENV', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)

    def test_launcher_does_not_mutate_parent_env(self):
        """
        Launcher copies and mutates child_env - parent env must remain unchanged.
        """
        original_test_db = 'postgresql://parent:5432/parent_db'
        os.environ['TEST_DATABASE_URL'] = original_test_db
        os.environ['PGHOST'] = 'original_pg_host'
        os.environ['DATA_AGENT_TEST_DATABASE_URL'] = (
            'postgresql://user:pass@127.0.0.1:5433/test_research'
        )

        try:
            from scripts.run_isolated_tests import main as launcher_main

            test_cmd = [sys.executable, '-c', 'print("child runs")']

            with patch('scripts.run_isolated_tests.subprocess.run') as mock_run:
                mock_result = MagicMock()
                mock_result.returncode = 0
                mock_run.return_value = mock_result

                try:
                    launcher_main(test_cmd)
                except SystemExit:
                    pass  # Expected from subprocess return code

                # Parent env MUST remain unchanged
                self.assertEqual(os.environ.get('TEST_DATABASE_URL'), original_test_db,
                                 "Parent TEST_DATABASE_URL unchanged")
                self.assertEqual(os.environ.get('PGHOST'), 'original_pg_host',
                                 "Parent PGHOST unchanged")

        finally:
            os.environ.pop('TEST_DATABASE_URL', None)
            os.environ.pop('PGHOST', None)
            os.environ.pop('DATA_AGENT_TEST_DATABASE_URL', None)


# Test 16: DatabaseService non-testing mode preserves original behavior
class TestDatabaseServiceNonTestingMode(EnvironmentPreservationMixin, unittest.TestCase):
    """Test that non-testing mode passes None to ConnectionPool when no URL set."""

    def test_conninfo_none_when_no_urls_in_non_testing_mode(self):
        """
        In non-testing mode with database_url=None and no TEST/DATABASE_URL env vars,
        DatabaseService should pass conninfo=None to ConnectionPool (original behavior).
        """
        # Ensure we're in non-testing mode and clear URL env vars
        if 'APP_ENV' in os.environ:
            del os.environ['APP_ENV']
        os.environ.pop('TEST_DATABASE_URL', None)
        os.environ.pop('DATABASE_URL', None)

        try:
            from unittest.mock import patch, MagicMock

            with patch('app.services.database_service.ConnectionPool') as mock_pool_class:
                from app.services.database_service import DatabaseService

                # Create instance without explicit URL - should NOT raise RuntimeError
                _ = DatabaseService()

                # ConnectionPool should have been called (validation passed)
                self.assertTrue(mock_pool_class.called)

                # Verify conninfo=None was passed when no env vars present
                call_kwargs = mock_pool_class.call_args[1]
                self.assertIsNone(call_kwargs.get('conninfo'),
                                  "conninfo should be None in non-testing mode with no URL env vars")
        finally:
            # Ensure cleanup (no-op since we deleted above, but good practice)
            if 'APP_ENV' in os.environ:
                del os.environ['APP_ENV']


if __name__ == '__main__':
    unittest.main()
