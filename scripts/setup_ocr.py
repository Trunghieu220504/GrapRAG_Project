"""Install only the language files needed by PyMuPDF's bundled OCR engine."""
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / 'data' / 'models' / 'tessdata'


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    records = {}
    for language in ('vie', 'eng'):
        url = f'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{language}.traineddata'
        path = DESTINATION / (language + '.traineddata')
        if not path.exists():
            request = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urlopen(request, timeout=90) as response:
                payload = response.read()
            if len(payload) < 100000 or payload[:20].lstrip().startswith((b'<', b'{')):
                raise RuntimeError('Unexpected OCR data response')
            temporary = path.with_suffix('.download')
            temporary.write_bytes(payload)
            temporary.replace(path)
        records[language] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'url': url}
        print(language, path.stat().st_size, 'bytes ready')
    (DESTINATION / 'manifest.json').write_text(json.dumps(records, indent=2), encoding='utf-8')
    print('OCR data ready:', DESTINATION)


if __name__ == '__main__':
    main()
