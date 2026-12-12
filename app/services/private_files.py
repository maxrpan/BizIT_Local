"""Validation and safe downloads for private proof files."""
import base64
import binascii

from fastapi import HTTPException, Response

from app.schemas import EVIDENCE_FILE_LIMIT


async def bounded_json_body(request, limit):
    body = bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk) > limit:
            raise HTTPException(413,'Превышен допустимый размер материалов')
        body.extend(chunk)
    return body


def decode_file(encoded, media_type):
    try:
        contents = base64.b64decode(encoded,validate=True)
    except binascii.Error as error:
        raise HTTPException(422,'Не удалось прочитать вложение') from error
    if not contents or len(contents) > EVIDENCE_FILE_LIMIT:
        raise HTTPException(413,'Каждый материал должен помещаться в 2 МиБ')
    if media_type == 'application/pdf':
        if not contents.startswith(b'%PDF-') or b'%%EOF' not in contents[-1024:]:
            raise HTTPException(422,'Прикрепите корректный PDF')
    else:
        try:
            text = contents.decode('utf-8-sig')
        except UnicodeDecodeError as error:
            raise HTTPException(422,'TXT должен быть в UTF-8') from error
        if not text.strip() or any(ord(char)<32 and char not in '\n\r\t' for char in text):
            raise HTTPException(422,'Прикрепите читаемый TXT')
    return contents


def download_file(contents, media_type, safe_basename):
    extension = 'pdf' if media_type == 'application/pdf' else 'txt'
    return Response(contents,media_type='application/octet-stream',
                    headers={'Content-Disposition':f'attachment; filename="{safe_basename}.{extension}"'})
