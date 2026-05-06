import re
from bs4 import BeautifulSoup
from pyvi import ViTokenizer
from underthesea import word_tokenize

# A sample stopword list for Vietnamese (in a real scenario, read from a file)
VIETNAMESE_STOPWORDS = {"và", "là", "của", "các", "có", "trong", "để", "với", "cho", "những"}

def remove_html_tags(text: str) -> str:
    soup = BeautifulSoup(text, "html.parser")
    return soup.get_text()

def remove_punctuation(text: str) -> str:
    # Remove all punctuation and special characters
    return re.sub(r'[^\w\s]', '', text)

def lowercase_text(text: str) -> str:
    return text.lower()

def tokenize_vietnamese(text: str, engine: str = "pyvi") -> str:
    """
    Tokenize Vietnamese text. 
    Can use pyvi (ViTokenizer) or underthesea (word_tokenize)
    """
    if engine == "pyvi":
        # Returns string with underscore between compound words
        return ViTokenizer.tokenize(text)
    elif engine == "underthesea":
        tokens = word_tokenize(text, format="text")
        return tokens
    else:
        return text

def remove_stopwords(text: str) -> str:
    words = text.split()
    filtered = [w for w in words if w.lower().replace("_", " ") not in VIETNAMESE_STOPWORDS]
    return " ".join(filtered)

def preprocess_pipeline(text: str) -> str:
    """
    Complete text preprocessing pipeline.
    """
    if not text:
        return ""
    text = remove_html_tags(text)
    text = remove_punctuation(text)
    text = lowercase_text(text)
    text = tokenize_vietnamese(text, engine="pyvi")
    text = remove_stopwords(text)
    return text.strip()
