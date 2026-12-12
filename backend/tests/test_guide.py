"""Guided mode reads timing from the page's own words, and never makes one up."""
from app.guide import build, classify, plan_step


def test_workout_sets_reps_tempo_rest():
    p = plan_step("Do 3 sets of 10 reps. Lower yourself for 2 seconds, pause for 1 second at the bottom, "
                  "then push back up for 1 second. Rest 60 seconds between sets.")
    assert p["sets"] == 3 and p["reps"] == 10
    assert p["tempo"] == {"down": 2, "hold": 1, "up": 1}
    assert p["rest"] == 60


def test_reps_alone_and_x_notation():
    assert plan_step("Aim for 12 dips.")["reps"] == 12
    p = plan_step("Work up to 3 x 8.")
    assert (p["sets"], p["reps"]) == (3, 8)


def test_breathing_478_in_one_step_and_words_for_numbers():
    p = plan_step("Breathe in through your nose for four seconds, hold your breath for seven, and breathe out "
                  "through your mouth for eight seconds. Repeat this cycle 4 times.")
    assert p["breath"] == {"in": 4, "hold": 7, "out": 8}
    assert p["cycles"] == 4


def test_hindi_and_marathi_breath_counts():
    hi = plan_step("नाक से ४ सेकंड तक साँस अंदर लें, ७ सेकंड साँस रोकें, फिर ८ सेकंड में साँस बाहर छोड़ें। इसे ४ बार दोहराएँ।")
    assert hi["breath"] == {"in": 4, "hold": 7, "out": 8} and hi["cycles"] == 4
    mr = plan_step("चार सेकंद श्वास आत घ्या, सात सेकंद श्वास रोखून धरा, आठ सेकंद श्वास बाहेर सोडा.")
    assert mr["breath"] == {"in": 4, "hold": 7, "out": 8}


def test_meditation_pause_and_minutes():
    assert plan_step("Notice the weight of your body for 30 seconds.")["pause"] == 30
    assert plan_step("Stay with your breath for two minutes.")["pause"] == 120


def test_no_number_means_no_timing():
    assert plan_step("Keep your shoulders down and your elbows pointing back.") == {}
    assert plan_step("Breathe slowly and let your shoulders drop.") == {}


def test_classify_kinds():
    assert classify("Bench dips for beginners", ["Do 3 sets of 10 reps."], False) == "workout"
    assert classify("4-7-8 breathing", ["Breathe in for 4 seconds, hold for 7, breathe out for 8."], False) == "breathing"
    assert classify("Kanda poha", ["Heat oil in a pan.", "Add salt."], True) == "cook"
    assert classify("A 10 minute bedtime wind-down for better sleep",
                    ["Lie down and breathe in for 4 seconds, out for 6.", "Notice your feet for 30 seconds."], False) == "sleep"
    assert classify("Fix a bike puncture", ["Remove the wheel.", "Find the hole."], False) == "steps"


def test_breath_spread_over_list_items_becomes_one_step():
    steps = [{"text": "Breathe in through your nose for 4 seconds.", "seconds": 4, "check": "", "anchor": "b1"},
             {"text": "Hold your breath for 7 seconds.", "seconds": 7, "check": "", "anchor": "b2"},
             {"text": "Breathe out through your mouth for 8 seconds.", "seconds": 8, "check": "", "anchor": "b3"},
             {"text": "Repeat 4 times.", "seconds": 0, "check": "", "anchor": "b4"},
             {"text": "Then lie still and notice how your body feels for 30 seconds.", "seconds": 30, "check": "", "anchor": "b5"}]
    g = build("4-7-8 breathing before sleep", steps, False)
    assert g["kind"] in ("breathing", "sleep")
    assert len(g["steps"]) == 2
    assert g["steps"][0]["plan"]["breath"] == {"in": 4, "hold": 7, "out": 8}
    assert g["steps"][0]["plan"]["cycles"] == 4
    assert g["steps"][0]["anchors"] == ["b1", "b2", "b3", "b4"]
    assert g["steps"][1]["plan"]["pause"] == 30


def test_bounded_input():
    p = plan_step("Do 9999 sets of 99999 reps. " * 200)
    assert p["sets"] <= 20 and p["reps"] <= 100


def test_a_held_stretch_is_a_hold_not_a_breath():
    p = plan_step("Finish with a triceps stretch: reach one hand down between your shoulder blades and hold for 20 seconds on each side.")
    assert p == {"hold": 20, "sides": 2}


def test_hindi_repeat_is_cycles_not_reps():
    p = plan_step("नाक से ४ सेकंड तक साँस अंदर लें, ७ सेकंड साँस रोकें, फिर ८ सेकंड में धीरे-धीरे साँस बाहर छोड़ें। इसे ४ बार दोहराएँ।")
    assert "reps" not in p and p["cycles"] == 4
