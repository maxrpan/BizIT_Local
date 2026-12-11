"""Bounded text extraction worker. It never renders or executes PDF content."""
from io import BytesIO
import json
import sys

from pypdf import PdfReader, apply_configuration
from pypdf.errors import PdfReadError


TEXT_LIMIT = 12_000
PDF_LIMIT = 5 * 1024 * 1024


def extract_pdf(data):
    if not data.startswith(b'%PDF-'):
        raise ValueError('Файл не является PDF')
    limit = 2 * 1024 * 1024
    with apply_configuration(
        maximum_declared_stream_length=PDF_LIMIT,
        array_based_stream_maximum_output_length=limit,
        zlib_maximum_output_length=limit,
        lzw_maximum_output_length=limit,
        run_length_maximum_output_length=limit,
        brotli_maximum_output_length=limit,
        jbig2dec_binary=None,
        stream_decoding_work_maximum_length=12*limit,
        xform_maximum_invocations_per_extraction=100,
        page_tree_maximum_entries=200,
        page_tree_maximum_depth=20,
    ):
        reader = PdfReader(BytesIO(data),strict=True,xref_stream_maximum_entries=50_000)
        if reader.is_encrypted:
            raise ValueError('PDF с паролем не поддерживается')
        if len(reader.pages) > 20:
            raise ValueError('В PDF должно быть не больше 20 страниц')
        chunks = []
        size = 0
        scan_pages = False
        for page in reader.pages:
            chunk = page.extract_text().strip()
            if not chunk:
                scan_pages = True
                continue
            remaining = TEXT_LIMIT - size - (2 if chunks else 0)
            if len(chunk) > remaining:
                if remaining > 0:
                    chunks.append(chunk[:remaining])
                return {'text':'\n\n'.join(chunks),'truncated':True,'pages_without_text':scan_pages}
            chunks.append(chunk)
            size += len(chunk)+(2 if len(chunks)>1 else 0)
        if not chunks:
            raise ValueError('В PDF нет текстового слоя. Для скана загрузите страницу как фото.')
        return {'text':'\n\n'.join(chunks),'truncated':False,'pages_without_text':scan_pages}


def main():
    data = sys.stdin.buffer.read(PDF_LIMIT+1)
    if len(data) > PDF_LIMIT:
        result = {'error':'Размер PDF превышает 5 МиБ'}
    else:
        try:
            result = extract_pdf(data)
        except PdfReadError:
            result = {'error':'PDF повреждён или слишком сложен для обработки'}
        except ValueError as error:
            result = {'error':str(error)}
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    main()
