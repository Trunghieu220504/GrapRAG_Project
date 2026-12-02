"""Entity hygiene: clean names, reject extraction noise, and compute a canonical identity key.

The extractor works on OCR'd textbook pages, so it also emits footnote markers, document numbers,
running headers and generic nouns. They never connect to anything and only fragment the graph.
"""
import re
import unicodedata

EDGE_CHARS = ' \t\r\n"\'“”‘’()[]{}:;,.…-–—*'
FUNCTION_WORDS = {'các', 'của', 'và', 'là', 'những', 'một', 'với', 'để', 'cho', 'bởi',
                  'trong', 'từ', 'như', 'thì', 'mà'}
LEADING_FUNCTION_WORDS = {'của', 'và', 'là', 'với', 'để', 'bởi', 'thì', 'mà'}
# Roles and generic labels that are not named entities, even when capitalised.
GENERIC_NAMES = {'tập thể tác giả', 'ban chỉ đạo', 'ban biên soạn', 'hội đồng biên soạn',
                 'chủ biên', 'tác giả', 'chủ tịch nước', 'tổng bí thư', 'chủ tịch', 'sđd',
                 'sđđ', 'tlđd', 'nxb', 'ibid', 'quyết định', 'giáo trình',
                 'đồng chí', 'chủ bút', 'tổng biên tập', 'tay sai'}
PLACES = {'hà nội', 'sài gòn', 'việt nam', 'pháp', 'mỹ', 'nga', 'anh', 'pari', 'mátxcơva', 'huế',
          'trung quốc', 'liên xô', 'nghệ an'}
# Surface variants of the same person. Applied to PERSON entities only.
# "Nguoi" (capitalised, third person) denotes Ho Chi Minh throughout this textbook; edit for other corpora.
PERSON_ALIASES = {'hồ chủ tịch': 'hồ chí minh', 'bác hồ': 'hồ chí minh', 'người': 'hồ chí minh',
                  'chí minh': 'hồ chí minh'}
HONORIFICS = ('chủ tịch ', 'đồng chí ', 'lãnh tụ ', 'cụ ', 'bác ', 'ông ', 'president ')
# Pages that list committees, tables of contents, etc. carry no pedagogical content.
FRONT_MATTER = ('BAN CHỈ ĐẠO BIÊN SOẠN', 'HỘI ĐỒNG BIÊN SOẠN', 'TẬP THỂ TÁC GIẢ', 'MỤC LỤC')
CITATION_MARK = re.compile(r'^(?:t|tr|tt|tap|trang)\.?\s*\d+(?:\s*[-–]\s*\d+)?$', re.IGNORECASE)
DOCUMENT_NUMBER = re.compile(r'^[\dĐA-Z][\dĐA-Z\-/.]*$')


def tidy(name):
    return ' '.join(name.strip(EDGE_CHARS).split())


def clean_name(name):
    name = tidy(name)
    if len(name.split()) >= 2 and name == name.upper() and any(c.isalpha() for c in name):
        name = name.capitalize()  # a running header typed in capitals names the same thing in sentence case
    return name


def normalize_type(name, type_):
    """Lower-case "people" (nhan dan, can bo, con nguoi) are groups or notions, not named persons."""
    return 'CONCEPT' if type_ == 'PERSON' and name[:1].islower() else type_


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn').replace('đ', 'd')


def is_front_matter(text):
    head = ' '.join(text.split())[:140].upper()
    return any(marker in head for marker in FRONT_MATTER)


def is_noise(name, type_=None):
    name = tidy(name)  # not clean_name: the ALL-CAPS header check needs the original casing
    words = name.split()
    lower = name.casefold()
    if len(name) < 2 or len(name) > 160 or len(words) > 32:
        return True
    if not any(c.isalpha() for c in name):
        return True
    if CITATION_MARK.match(name) or lower in GENERIC_NAMES:
        return True
    if any(c.isdigit() for c in name) and DOCUMENT_NUMBER.match(name):
        return True
    if len(words) >= 9 and name == name.upper():
        return True  # running page header
    if words[-1].casefold() in FUNCTION_WORDS or words[0].casefold() in LEADING_FUNCTION_WORDS:
        return True  # fragment cut mid-phrase
    if len(words) == 1 and name[0].islower():
        return True  # stray common word
    if type_ == 'PERSON' and (any(c.isdigit() for c in name) or lower in PLACES):
        return True
    return False


def canonical_key(name, type_=None):
    """Identity key: case, punctuation and (for multi-word names) OCR diacritic slips do not split an entity."""
    text = ' '.join(re.sub(r'[^\w\s]', ' ', unicodedata.normalize('NFC', name).casefold()).split())
    if type_ == 'PERSON':
        for prefix in HONORIFICS:
            if text.startswith(prefix) and len(text[len(prefix):].split()) >= 2:
                text = text[len(prefix):]
                break
        text = PERSON_ALIASES.get(text, text)
    return fold(text) if len(text.split()) >= 2 else text
