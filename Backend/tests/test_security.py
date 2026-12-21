from app.core.security import hash_password,verify_password,create_access_token,decode_token
def test_password():
 h=hash_password('Secure123!'); assert verify_password('Secure123!',h); assert not verify_password('bad',h)
def test_jwt():
 token=create_access_token('employee-1'); assert decode_token(token)['sub']=='employee-1'
