def test_version_is_exposed():
    import castbridge
    assert castbridge.__version__ == "0.1.0"


def test_subpackages_importable():
    import castbridge.core
    import castbridge.sender
    import castbridge.sender.protocol
    import castbridge.sender.timing
