"""Bounded text extraction worker. It never renders or executes PDF content."""
from io import BytesIO
import json
import sys

from pypdf import PdfReader, apply_configuration
from pypdf.errors import PdfReadError


TEXT_LIMIT = 12_000
PDF_LIMIT = 5 * 1024 * 1024
CHAT_PDF_LIMIT = 10 * 1024 * 1024


def extract_pdf(data, *, labeled=False):
    if not data.startswith(b'%PDF-'):
        raise ValueError('Файл не является PDF')
    limit = 2 * 1024 * 1024
    with apply_configuration(
        maximum_declared_stream_length=CHAT_PDF_LIMIT if labeled else PDF_LIMIT,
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
        empty_pages = []
        for number, page in enumerate(reader.pages, 1):
            chunk = page.extract_text().strip()
            if not chunk:
                empty_pages.append(str(number))
                continue
            if labeled:
                chunk = f'[Страница {number}]\n{chunk}'
            remaining = TEXT_LIMIT - size - (2 if chunks else 0)
            if len(chunk) > remaining:
                if labeled:
                    raise ValueError('Больше 12 000 символов. Выберите нужные страницы.')
                if remaining > 0:
                    chunks.append(chunk[:remaining])
                return {'text':'\n\n'.join(chunks),'truncated':True,'pages_without_text':bool(empty_pages)}
            chunks.append(chunk)
            size += len(chunk)+(2 if len(chunks)>1 else 0)
        if not chunks:
            raise ValueError('В PDF нет текстового слоя. Для скана загрузите страницу как фото.')
        text = '\n\n'.join(chunks)
        if labeled:
            note = 'Страницы без текста: ' + ', '.join(empty_pages) + '.' if empty_pages else ''
            return {'text': text, 'note': note}
        return {'text':text,'truncated':False,'pages_without_text':bool(empty_pages)}


def main():
    labeled = '--chat' in sys.argv[1:]
    limit = CHAT_PDF_LIMIT if labeled else PDF_LIMIT
    data = sys.stdin.buffer.read(limit + 1)
    if len(data) > limit:
        result = {'error': f'Размер PDF превышает {limit // 1024**2} МиБ'}
    else:
        try:
            result = extract_pdf(data, labeled=labeled)
        except PdfReadError:
            result = {'error':'PDF повреждён или слишком сложен для обработки'}
        except ValueError as error:
            result = {'error':str(error)}
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    main()
