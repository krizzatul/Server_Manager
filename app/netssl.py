"""Conexiunile HTTPS PE CARE LE FACE panoul (descărcări, actualizări, alerte) verifică certificatele prin Windows.

Un Windows proaspăt instalat are puține certificate rădăcină și le aduce la nevoie; Python nu știe să i le ceară
și eșua cu CERTIFICATE_VERIFY_FAILED. truststore face verificarea prin Windows.

ATENȚIE: truststore se folosește DOAR pentru conexiunile de ieșire. Nu se aplică global (inject_into_ssl): pe
Windows ar verifica și conexiunile care VIN spre panou și ar cere fiecărui browser un certificat de client, deci
panoul ar închide toate conexiunile (1.33.2).
"""
import ssl
import urllib.request


def client_context() -> ssl.SSLContext:
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


def install():
    """urllib.request.urlopen(...) fără context explicit folosește de acum verificarea prin Windows."""
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=client_context())))
