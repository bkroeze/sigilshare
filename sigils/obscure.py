import random
import re
import string
from hashlib import sha256


ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
SCALES = [(1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")]
HASH_SLICES = {
    "hash-8": (0, 8),
    "hash-10": (8, 18),
    "hash-12": (18, 30),
}


def number_to_words(value):
    value = int(value)
    if value < 0:
        return "minus " + number_to_words(abs(value))
    if value < 20:
        return ONES[value]
    if value < 100:
        tens, remainder = divmod(value, 10)
        return TENS[tens] if remainder == 0 else f"{TENS[tens]} {ONES[remainder]}"
    if value < 1000:
        hundreds, remainder = divmod(value, 100)
        return f"{ONES[hundreds]} hundred" if remainder == 0 else f"{ONES[hundreds]} hundred {number_to_words(remainder)}"
    for scale, name in SCALES:
        if value >= scale:
            lead, remainder = divmod(value, scale)
            words = f"{number_to_words(lead)} {name}"
            return words if remainder == 0 else f"{words} {number_to_words(remainder)}"
    return str(value)


def replace_numbers(text):
    return re.sub(r"\d+", lambda match: number_to_words(match.group(0)), text)


def obscure_target(text, mode):
    if mode in HASH_SLICES:
        start, end = HASH_SLICES[mode]
        return sha256(text.encode("utf-8")).hexdigest()[start:end]

    text = replace_numbers(text).lower()
    kept_punctuation = "$£#" if mode == "obscured-bk" else ""
    text = "".join(
        char
        for char in text
        if (char not in string.punctuation or char in kept_punctuation) and not char.isspace()
    )

    seen = set()
    unique_chars = []
    for char in text:
        if char in seen:
            continue
        seen.add(char)
        unique_chars.append(char)

    if mode == "obscured-og":
        unique_chars = [char for char in unique_chars if char not in "aeiou"]

    random.shuffle(unique_chars)
    return "".join(unique_chars)
