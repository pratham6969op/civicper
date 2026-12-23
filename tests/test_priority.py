from civicfix.priority import classify


def test_low_tier():
    assert classify("Other", "anything else", "Cosmetic issue") == ("low", 96)


def test_medium_tier():
    assert classify("Roads", "pothole (minor)", "Small pothole") == ("medium", 36)


def test_high_tier():
    assert classify("Roads", "pothole (main road)", "Deep pothole") == ("high", 12)


def test_critical_and_escalation():
    assert classify("Water", "pipeline burst", "Pipe burst near homes") == ("critical", 4)
    assert classify("Sanitation", "garbage on road", "Fire near garbage") == ("critical", 4)


def test_optional_blank_sub_issue():
    assert classify("Roads", "", "General rough road surface") == ("medium", 36)
    assert classify("Electricity", "", "Live wire sparking near pole") == ("high", 12)
    assert classify("Other", "", "Minor cosmetic issue") == ("low", 96)
