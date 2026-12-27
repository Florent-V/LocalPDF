import ipaddress
from abc import ABC, abstractmethod
from urllib.parse import urlparse

from fastapi import HTTPException

# Blocks SSRF to link-local addresses (this range covers the AWS/GCP/Azure
# cloud metadata endpoint, 169.254.169.254) while still allowing loopback
# and private-LAN addresses, since pointing at a self-hosted server on the
# user's own network is the whole point of this setting.
_BLOCKED_HOSTNAMES = ("metadata.google.internal",)


def validate_base_url(base_url: str) -> None:
    """Checks a user-supplied provider URL, whatever the provider."""
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL du provider invalide.")

    hostname = parsed.hostname
    if hostname.lower() in _BLOCKED_HOSTNAMES:
        raise ValueError("URL du provider non autorisée.")

    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        return
    if addr.is_link_local or addr.is_multicast or addr.is_unspecified or addr.is_reserved:
        raise ValueError("URL du provider non autorisée.")


def upstream_error(label: str, status_code: int) -> HTTPException:
    """Error answered by a provider, without its body (it may reveal internals).

    401/403 become 502: on our API, 401 means "session closed" and makes the
    frontend restart the login flow.
    """
    if status_code in (401, 403):
        return HTTPException(
            status_code=502,
            detail=f"Le provider {label} a refusé l'accès : vérifiez la clé API.",
        )
    return HTTPException(status_code=status_code, detail=f"Le provider {label} a renvoyé une erreur.")


def unreadable_answer(label: str) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail=f"Réponse illisible du provider {label} : vérifiez l'URL de base.",
    )


class AIProvider(ABC):
    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Envoie un prompt et retourne la réponse textuelle du modèle."""
