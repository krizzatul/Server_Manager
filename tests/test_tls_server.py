"""1.33.2: truststore aplicat global închidea pe Windows toate conexiunile spre panou. Trebuie folosit doar la ieșire."""
import ssl


def test_ssl_nu_e_modificat_global():
    from app import main
    assert main.app          # importul panoului nu trebuie să schimbe ssl.SSLContext
    assert ssl.SSLContext.__module__ == "ssl"
    assert ssl.create_default_context().__class__.__module__ == "ssl"


def test_context_de_iesire():
    from app.netssl import client_context
    ctx = client_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
