

def test_greek_pay_text_scores_for_remuneration():
    from extractor.sections import REMUNERATION, score_chunk
    text = ("Έκθεση Αποδοχών 2025. Οι σταθερές αποδοχές του Διευθύνοντος Συμβούλου και οι αμοιβές "
            "των μελών του Διοικητικού Συμβουλίου ανήλθαν σε 250.000 ευρώ.")
    assert score_chunk(text, REMUNERATION, boost_statements=False) > 0
