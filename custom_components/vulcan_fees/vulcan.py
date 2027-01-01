from __future__ import annotations

from html import unescape
import logging
import re
from typing import Any
from urllib.parse import (
    parse_qsl,
    quote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

from aiohttp import ClientError, ClientSession
from yarl import URL

_LOGGER = logging.getLogger(__name__)


class VulcanError(Exception):
    pass


class VulcanFeesClient:
    _USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/150.0.0.0 Safari/537.36"
    )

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

    async def _request_text(
        self,
        method: str,
        url: str | URL,
        data: dict[str, str] | None = None,
        referer: str | None = None,
    ) -> tuple[str, str]:
        current_url = URL(url, encoded=True) if isinstance(url, str) else url
        current_method = method
        current_data = data
        current_referer = referer
        redirect_history: list[str] = []

        for _ in range(10):
            sent_cookies = ",".join(
                self._session.cookie_jar.filter_cookies(current_url).keys()
            )
            headers = {"User-Agent": self._USER_AGENT}
            if current_referer:
                headers["Referer"] = current_referer
                if current_method.upper() not in {"GET", "HEAD"}:
                    referer_parts = urlsplit(current_referer)
                    headers["Origin"] = (
                        f"{referer_parts.scheme}://{referer_parts.netloc}"
                    )
            async with self._session.request(
                current_method,
                current_url,
                data=current_data,
                headers=headers,
                allow_redirects=False,
            ) as response:
                if response.status not in {301, 302, 303, 307, 308}:
                    if response.status >= 400:
                        request_path = urlsplit(str(current_url)).path
                        history = " -> ".join(redirect_history) or "none"
                        error_body = await response.content.read(8192)
                        error_html = error_body.decode(
                            response.charset or "utf-8",
                            errors="replace",
                        )
                        title_match = re.search(
                            r"<title[^>]*>(.*?)</title>",
                            error_html,
                            flags=re.IGNORECASE | re.DOTALL,
                        )
                        response_title = (
                            unescape(
                                re.sub(r"\s+", " ", title_match.group(1))
                            ).strip()
                            if title_match
                            else "no HTML title"
                        )
                        raise VulcanError(
                            f"HTTP {response.status} for {current_method} "
                            f"{request_path}; redirects: {history}; "
                            f"cookie names sent: {sent_cookies or 'none'}; "
                            f"server: {response.headers.get('Server', 'unknown')}; "
                            f"title: {response_title}."
                        )
                    response.raise_for_status()
                    return await response.text()

                location = response.headers.get("Location")
                if not location:
                    raise VulcanError(
                        "Vulcan redirect did not include a destination."
                    )

                current_referer = str(response.url)
                current_url = self._redirect_url(str(response.url), location)
                redirect_history.append(
                    f"{current_method} {response.status} -> "
                    f"{urlsplit(str(current_url)).path}"
                )
                if response.status == 303 or (
                    response.status in {301, 302}
                    and current_method.upper() != "HEAD"
                ):
                    current_method = "GET"
                    current_data = None

        raise VulcanError("Too many redirects while logging in to Vulcan.")

    async def async_get_fees(self) -> dict[str, Any]:
        stage = "opening Vulcan login page"
        try:
            student_login_url = (
                f"https://{self._student_host}/{self._unit}/Account/Login"
                "?returnUrl="
            )
            encoded_realm = quote(student_login_url, safe="")
            encoded_context = quote("auth=student&nslo=1", safe="")
            sso_return_url = (
                f"https://{self._logon_host}/{self._unit}/Fs/Ls"
                f"?wa=wsignin1.0&wtrealm={encoded_realm}"
                f"&wctx={encoded_context}"
            )
            logon_url = (
                f"https://{self._logon_host}/{self._unit}/Account/Logon"
                f"?returnUrl={quote(sso_return_url, safe='')}"
            )

            async with self._session.get(
                logon_url,
                headers={"User-Agent": self._USER_AGENT},
            ) as response:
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
                headers={
                    "User-Agent": self._USER_AGENT,
                    "Referer": logon_url,
                    "Origin": f"https://{self._logon_host}",
                    "X-Requested-With": "XMLHttpRequest",
                },
            ) as response:
                response.raise_for_status()
                login_info = await response.json()
            if not login_info.get("success"):
                raise VulcanError("Vulcan rejected the login lookup.")
            if login_info.get("data", {}).get("ShowCaptcha"):
                raise VulcanError("Vulcan requires CAPTCHA verification.")

            stage = "submitting Vulcan login and following redirects"
            federation_html, federation_url = await self._request_text(
                "POST",
                logon_url,
                {
                    "Login": self._login,
                    "Haslo": self._password,
                    "captcha-response": "",
                    "__RequestVerificationToken": token,
                },
                referer=logon_url,
            )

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

            stage = "completing Vulcan federation login and following redirects"
            await self._request_text(
                "POST",
                action,
                {"wa": wa, "wresult": wresult, "wctx": wctx},
                referer=federation_url,
            )

            stage = "reading student context from Vulcan"
            context_url = (
                f"https://{self._student_host}/{self._unit}/api/Context"
            )
            async with self._session.get(
                context_url,
                headers={"User-Agent": self._USER_AGENT},
            ) as response:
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
            async with self._session.get(
                fees_url,
                params={"key": key},
                headers={"User-Agent": self._USER_AGENT},
            ) as response:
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
