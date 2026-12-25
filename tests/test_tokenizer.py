from nexus.tokenizer import Tokenizer


def test_roundtrip_arabic_and_english():
    text = "القائمة list في بايثون Python تعمل بشكل جيد."
    tok = Tokenizer().train(text * 5, vocab_size=400)
    ids = tok.encode(text)
    assert tok.decode(ids) == text


def test_bpe_beats_raw_bytes_on_arabic():
    text = ("القائمة في بايثون تسلسل مرتّب قابل للتغيير. " * 200)
    tok = Tokenizer().train(text, vocab_size=900)
    sentences = ["القائمة في بايثون تسلسل مرتّب قابل للتغيير."]
    plain = tok.measure(sentences, normalize=False)
    assert plain["tokens_per_sentence"] < plain["bytes_per_sentence"] * 0.6
    assert plain["tokens_per_sentence"] > 0


def test_normalisation_does_not_increase_tokens():
    text = "التَّعْلِيم فِي بَايْثُون مَفِيد جِدًّا. " * 20
    tok = Tokenizer().train(text, vocab_size=500)
    sentences = ["التَّعْلِيم فِي بَايْثُون مَفِيد جِدًّا."]
    assert tok.measure(sentences, normalize=True)["tokens_per_sentence"] <= \
        tok.measure(sentences, normalize=False)["tokens_per_sentence"]


def test_save_and_load(tmp_path):
    tok = Tokenizer().train("hello world hello world " * 10, vocab_size=300)
    path = tok.save(tmp_path / "tok.json")
    again = Tokenizer.load(path)
    assert again.merges == tok.merges
    assert again.encode("hello world") == tok.encode("hello world")
