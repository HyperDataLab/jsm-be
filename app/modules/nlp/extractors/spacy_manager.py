import logging

from app.core.config import settings

logger = logging.getLogger(__name__)


class SpacyManager:
    """
    Quản lý tập trung spaCy pipeline cho NLP Feature Extractor.
    Tự động cache và tối ưu hóa hiệu năng (tắt NER để tăng tốc độ phân tích).
    """

    _nlp = None
    _init_attempted = False

    @classmethod
    def get_nlp(cls):
        if cls._nlp is not None:
            return cls._nlp

        if cls._init_attempted:
            return cls._nlp

        cls._init_attempted = True
        try:
            import spacy

            # Ưu tiên load model en_core_web_sm
            try:
                cls._nlp = spacy.load("en_core_web_sm", disable=["ner"])
            except OSError:
                if settings.LOCAL_MODE:
                    cls._nlp = spacy.blank("en")
                    if "sentencizer" not in cls._nlp.pipe_names:
                        cls._nlp.add_pipe("sentencizer")
                    return cls._nlp
                # Nếu chưa download model, thử download nhanh
                try:
                    logger.info("Downloading en_core_web_sm model for spaCy...")
                    from spacy.cli import download

                    download("en_core_web_sm")
                    cls._nlp = spacy.load("en_core_web_sm", disable=["ner"])
                except Exception as dl_err:
                    logger.warning(
                        f"Could not download en_core_web_sm: {dl_err}. Creating blank English model."
                    )
                    cls._nlp = spacy.blank("en")
                    if "sentencizer" not in cls._nlp.pipe_names:
                        cls._nlp.add_pipe("sentencizer")

            return cls._nlp
        except ImportError:
            logger.warning("spaCy is not installed. Using rule-based linguistic fallback.")
            return None
