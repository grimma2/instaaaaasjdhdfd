"""Instagram Reels upload via Graph API resumable protocol."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

ProgressCallback = Callable[[str], None]


@dataclass(frozen=True)
class InstagramCredentials:
    ig_user_id: str
    access_token: str
    fb_page_id: str = ""
    api_version: str = "v25.0"

    @property
    def graph_base(self) -> str:
        return f"https://graph.facebook.com/{self.api_version}"

    @property
    def rupload_base(self) -> str:
        return f"https://rupload.facebook.com/ig-api-upload/{self.api_version}"


class InstagramUploadError(RuntimeError):
    pass


def _notify(callback: ProgressCallback | None, message: str) -> None:
    if callback:
        callback(message)


def create_container(
    credentials: InstagramCredentials,
    caption: str = "",
    *,
    on_progress: ProgressCallback | None = None,
) -> str:
    response = requests.post(
        f"{credentials.graph_base}/{credentials.ig_user_id}/media",
        data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption,
            "access_token": credentials.access_token,
        },
        timeout=60,
    )
    payload = response.json()
    if "id" not in payload:
        raise InstagramUploadError(f"Не удалось создать контейнер: {payload}")
    container_id = payload["id"]
    _notify(on_progress, f"Контейнер создан: {container_id}")
    return container_id


def upload_file(
    credentials: InstagramCredentials,
    container_id: str,
    video_path: Path,
    *,
    on_progress: ProgressCallback | None = None,
) -> None:
    file_size = video_path.stat().st_size
    _notify(on_progress, f"Загрузка файла на Meta ({file_size} байт)...")

    with video_path.open("rb") as video_file:
        response = requests.post(
            f"{credentials.rupload_base}/{container_id}",
            headers={
                "Authorization": f"OAuth {credentials.access_token}",
                "offset": "0",
                "file_size": str(file_size),
                "Content-Type": "application/octet-stream",
            },
            data=video_file,
            timeout=600,
        )

    payload = response.json() if response.content else {}
    if response.status_code >= 400:
        raise InstagramUploadError(
            f"Ошибка загрузки файла ({response.status_code}): {payload or response.text}"
        )
    _notify(on_progress, "Файл отправлен, ждём обработку Instagram...")


def wait_until_finished(
    credentials: InstagramCredentials,
    container_id: str,
    *,
    timeout_sec: int = 300,
    poll_sec: int = 5,
    on_progress: ProgressCallback | None = None,
) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        response = requests.get(
            f"{credentials.graph_base}/{container_id}",
            params={"fields": "status_code", "access_token": credentials.access_token},
            timeout=30,
        )
        payload = response.json()
        status = payload.get("status_code")
        _notify(on_progress, f"Статус обработки: {status}")

        if status == "FINISHED":
            return
        if status == "ERROR":
            raise InstagramUploadError(f"Instagram вернул ERROR: {payload}")

        time.sleep(poll_sec)

    raise InstagramUploadError(f"Таймаут ожидания обработки контейнера {container_id}")


def publish(
    credentials: InstagramCredentials,
    container_id: str,
    *,
    on_progress: ProgressCallback | None = None,
) -> str:
    response = requests.post(
        f"{credentials.graph_base}/{credentials.ig_user_id}/media_publish",
        data={
            "creation_id": container_id,
            "access_token": credentials.access_token,
        },
        timeout=60,
    )
    payload = response.json()
    if "id" not in payload:
        raise InstagramUploadError(f"Ошибка публикации: {payload}")
    media_id = payload["id"]
    _notify(on_progress, f"Опубликовано, media id: {media_id}")
    return media_id


def verify_credentials(credentials: InstagramCredentials) -> dict:
    """Check that token can see the IG account linked to the Facebook Page."""
    if credentials.fb_page_id:
        response = requests.get(
            f"{credentials.graph_base}/{credentials.fb_page_id}",
            params={
                "fields": "id,name,instagram_business_account{id,username}",
                "access_token": credentials.access_token,
            },
            timeout=30,
        )
        payload = response.json()
        if "error" in payload:
            raise InstagramUploadError(f"Проверка Page не прошла: {payload['error']}")

        ig = payload.get("instagram_business_account") or {}
        if str(ig.get("id", "")) != str(credentials.ig_user_id):
            raise InstagramUploadError(
                "IG User ID не совпадает с аккаунтом, привязанным к этой Facebook Page. "
                f"Ожидали {credentials.ig_user_id}, у Page: {ig.get('id')}"
            )
        return {
            "page_id": payload.get("id"),
            "page_name": payload.get("name"),
            "ig_user_id": ig.get("id"),
            "ig_username": ig.get("username"),
        }

    response = requests.get(
        f"{credentials.graph_base}/{credentials.ig_user_id}",
        params={"fields": "id,username", "access_token": credentials.access_token},
        timeout=30,
    )
    payload = response.json()
    if "error" in payload:
        raise InstagramUploadError(f"Проверка IG аккаунта не прошла: {payload['error']}")
    return {
        "ig_user_id": payload.get("id"),
        "ig_username": payload.get("username"),
    }


def upload_reel(
    credentials: InstagramCredentials,
    video_path: Path,
    caption: str = "",
    *,
    on_progress: ProgressCallback | None = None,
) -> str:
    if not video_path.is_file():
        raise InstagramUploadError(f"Файл не найден: {video_path}")

    container_id = create_container(credentials, caption, on_progress=on_progress)
    upload_file(credentials, container_id, video_path, on_progress=on_progress)
    wait_until_finished(credentials, container_id, on_progress=on_progress)
    return publish(credentials, container_id, on_progress=on_progress)
