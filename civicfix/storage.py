import os
import uuid
import requests


def upload_file(file_storage, folder="reports"):
    if not file_storage or not file_storage.filename:
        return None
    supabase_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not supabase_url or not service_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required to upload files")

    extension = os.path.splitext(file_storage.filename)[1].lower() or ".jpg"
    object_name = f"{folder}/{uuid.uuid4().hex}{extension}"
    upload_url = f"{supabase_url.rstrip('/')}/storage/v1/object/reports/{object_name}"
    response = requests.post(
        upload_url,
        headers={"Authorization": f"Bearer {service_key}", "apikey": service_key},
        data=file_storage.read(),
        timeout=30,
    )
    response.raise_for_status()
    return f"{supabase_url.rstrip('/')}/storage/v1/object/public/reports/{object_name}"
