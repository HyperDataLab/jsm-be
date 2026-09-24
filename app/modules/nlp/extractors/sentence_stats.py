from typing import List
import numpy as np

from app.modules.nlp.schemas.article_features import SentenceLengthDistribution


def compute_sentence_length_distribution(lengths: List[int]) -> SentenceLengthDistribution:
    """
    Tính toán phân phối phân vị độ dài câu theo đúng đặc tả:
    P10, P25, P50 (Median), P75, P90, Mean, StdDev.
    """
    if not lengths:
        return SentenceLengthDistribution(
            p10=0.0,
            p25=0.0,
            p50=0.0,
            p75=0.0,
            p90=0.0,
            mean=0.0,
            std_dev=0.0,
        )

    arr = np.array(lengths, dtype=float)
    p10 = float(np.percentile(arr, 10))
    p25 = float(np.percentile(arr, 25))
    p50 = float(np.percentile(arr, 50))
    p75 = float(np.percentile(arr, 75))
    p90 = float(np.percentile(arr, 90))
    mean_val = float(np.mean(arr))
    std_val = float(np.std(arr))

    return SentenceLengthDistribution(
        p10=round(p10, 2),
        p25=round(p25, 2),
        p50=round(p50, 2),
        p75=round(p75, 2),
        p90=round(p90, 2),
        mean=round(mean_val, 2),
        std_dev=round(std_val, 2),
    )
