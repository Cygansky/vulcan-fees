from __future__ import annotations

from html import unescape
import logging
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from aiohttp import ClientError, ClientSession
from yarl import URL

_LOGGER = logging.getLogger(__name__)


class VulcanError(Exception):
    pass


class VulcanFeesClient:
    def __init__(
        self,
        session: ClientSession,
        login: str,
        password: str,
        unit: str,
    ) -> None:
        self._session = session
        self._login = login
        self._password = password
        self._unit = unit.strip().lower().strip("/")
        self._logon_host = "dziennik-logowanie.vulcan.net.pl"
        self._student_host = "dziennik-uczen.vulcan.net.pl"

    @staticmethod
    def _match(html: str, pattern: str) -> str:
        match = re.search(pattern, html)
        if not match:
            raise VulcanError("Nie znaleziono oczekiwanego pola odpowiedzi Vulcan.")
        return unescape(match.group(1))

    @staticmethod
    def _redirect_url(base_url: str, location: str) -> URL:
        absolute_url = urljoin(base_url, location)
        parts = urlsplit(absolute_url)
        query = urlencode(parse_qsl(parts.query, keep_blank_values=True))
        return URL(
            urlunsplit(
                (parts.scheme, parts.netloc, parts.path, query, parts.fragment)
            ),
            encoded=True,
        )

    async def async_get_fees(self) -> dict[str, Any]:
        stage = "opening Vulcan login page"
        try:
            logon_url = (
                f"https://{self._logon_host}/{self._unit}/Account/Logon"
                "?returnUrl=https%3a%2f%2f"
                f"{self._student_host}%2f{self._unit}%2fAccount%2fLogin"
            )

            async with self._session.get(logon_url) as response:
                response.raise_for_status()
                html = await response.text()

            stage = "parsing Vulcan login page"
            token = self._match(
                html,
                r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"',
            )
            nonce = self._match(html, r"nonce:\s*'([^']+)'")
            signature = self._match(html, r"signature:\s*'([^']+)'")

            stage = "checking Vulcan login requirements"
            query_url = f"https://{self._logon_host}/{self._unit}/Account/QueryUserInfo"
            async with self._session.post(
                query_url,
                data={
                    "login": self._login,
                    "__RequestVerificationToken": token,
                    "nonce": nonce,
                    "nonceSignature": signature,
                },
            ) as response:
                response.raise_for_status()
                login_info = await response.json()
            if not login_info.get("success"):
                raise VulcanError("Vulcan rejected the login lookup.")
            if login_info.get("data", {}).get("ShowCaptcha"):
                raise VulcanError("Vulcan requires CAPTCHA verification.")

            stage = "submitting Vulcan login"
            async with self._session.post(
                logon_url,
                data={
                    "Login": self._login,
                    "Haslo": self._password,
                    "captcha-response": "",
                    "__RequestVerificationToken": token,
                },
                allow_redirects=False,
            ) as response:
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if not location:
                        raise VulcanError(
                            "Vulcan login redirect did not include a destination."
                        )
                    federation_url = self._redirect_url(
                        str(response.url), location
                    )
                else:
                    response.raise_for_status()
                    federation_url = None
                    federation_html = await response.text()

            if federation_url is not None:
                async with self._session.get(federation_url) as response:
                    response.raise_for_status()
                    federation_html = await response.text()

            stage = "parsing Vulcan federation response"
            action = self._match(
                federation_html,
                r'<form[^>]+action="([^"]+)"',
            )
            wa = self._match(
                federation_html,
                r'name="wa" value="([^"]+)"',
            )
            wresult = self._match(
                federation_html,
                r'name="wresult" value="([^"]+)"',
            )
            wctx = self._match(
                federation_html,
                r'name="wctx" value="([^"]+)"',
            )

            stage = "completing Vulcan federation login"
            async with self._session.post(
                action,
                data={"wa": wa, "wresult": wresult, "wctx": wctx},
                allow_redirects=True,
            ) as response:
                response.raise_for_status()

            stage = "reading student context from Vulcan"
            context_url = (
                f"https://{self._student_host}/{self._unit}/api/Context"
            )
            async with self._session.get(context_url) as response:
                response.raise_for_status()
                context = await response.json()

            students = context.get("uczniowie", [])
            if not students:
                raise VulcanError("Nie znaleziono ucznia w odpowiedzi Vulcan.")
            key = students[0]["key"]

            stage = "reading fees from Vulcan"
            fees_url = (
                f"https://{self._student_host}/{self._unit}/api/Oplaty"
            )
            async with self._session.get(fees_url, params={"key": key}) as response:
                response.raise_for_status()
                fees = await response.json()

            active_accounts = [
                account
                for account in fees.get("kontaBankowe", [])
                if account.get("aktywne")
            ]
            if not active_accounts:
                raise VulcanError("Nie znaleziono aktywnego rachunku do płatności.")

            account = active_accounts[0]
            return {
                "amount": float(account.get("kwotaDoZaplaty", 0)),
                "account": account.get("numerKonta"),
                "title": account.get("tytulPlatnosci"),
                "operation": account.get("nazwaOperacji"),
                "synchronized": (
                    account.get("informacje", {}).get("dataSynchronizacji")
                ),
                "student": students[0].get("uczen"),
            }
        except VulcanError as err:
            raise VulcanError(f"{stage}: {err}") from err
        except (ClientError, KeyError, TypeError, ValueError) as err:
            raise VulcanError(f"{stage}: {err}") from err
