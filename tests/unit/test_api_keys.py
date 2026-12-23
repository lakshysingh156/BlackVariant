from blackvariant.security.keys import API_KEY_PREFIX, generate_api_key, hash_api_key


def test_generated_key_shape() -> None:
    generated = generate_api_key()
    assert generated.plaintext.startswith(API_KEY_PREFIX)
    assert len(generated.plaintext) == 3 + 43
    assert generated.prefix == generated.plaintext[:12]
    assert generated.plaintext.startswith(generated.prefix)
    assert len(generated.key_hash) == 64
    assert generated.key_hash == hash_api_key(generated.plaintext)
    assert generated.plaintext not in generated.key_hash


def test_keys_are_unique() -> None:
    keys = {generate_api_key().key_hash for _ in range(200)}
    assert len(keys) == 200


def test_hash_is_deterministic() -> None:
    assert hash_api_key("bv_example") == hash_api_key("bv_example")
    assert hash_api_key("bv_example") != hash_api_key("bv_examplf")
