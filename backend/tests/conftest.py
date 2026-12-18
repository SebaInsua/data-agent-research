import sys
from pathlib import Path

# Prepend .venv/Lib to path so jwt can be imported
venv_path = Path(__file__).parent.parent / '.venv' / 'Lib'
if venv_path.exists() and str(venv_path) not in sys.path:
    sys.path.insert(0, str(venv_path))

# Provide JWT shim if missing (test-only)
if 'jwt' not in sys.modules:
    try:
        import jwt
    except ImportError:
        # Create minimal JWT mock for test environments without PyJWT installed
        class MockJwtError(Exception):
            pass
        
        class MockInvalidTokenError(MockJwtError):
            pass
        
        class MockException(Exception):
            pass
            
        class _jwt_module:
            def __init__(self):
                self.exceptions = type('exceptions', (object,), {
                    'InvalidTokenError': MockInvalidTokenError,
                })()
            
            def encode(self, payload, secret, algorithm):
                # Return mock token for testing
                return "mock_jwt_token"
            
            def decode(self, token, secret, algorithms):
                if token == "invalid":
                    raise self.exceptions.InvalidTokenError("Invalid token")
                return {"sub": str(payload.get("sub", "00000000-0000-0000-0000-000000000000"))}
        
        jwt = _jwt_module()
