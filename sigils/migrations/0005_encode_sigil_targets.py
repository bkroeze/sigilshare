import base64
import binascii

from django.db import migrations


ENCODED_TARGET_PREFIX = "b64:"


def is_encoded_target(value):
    if not isinstance(value, str) or not value.startswith(ENCODED_TARGET_PREFIX):
        return False
    encoded = value[len(ENCODED_TARGET_PREFIX):]
    try:
        base64.b64decode(encoded.encode("ascii"), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, UnicodeEncodeError):
        return False
    return True


def encode_target(value):
    if not value or is_encoded_target(value):
        return value
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return ENCODED_TARGET_PREFIX + encoded


def decode_target(value):
    if not is_encoded_target(value):
        return value
    encoded = value[len(ENCODED_TARGET_PREFIX):]
    return base64.b64decode(encoded.encode("ascii"), validate=True).decode("utf-8")


def encode_existing_targets(apps, schema_editor):
    Sigil = apps.get_model("sigils", "Sigil")
    for sigil in Sigil.objects.only("pk", "target").iterator():
        encoded_target = encode_target(sigil.target)
        if encoded_target != sigil.target:
            Sigil.objects.filter(pk=sigil.pk).update(target=encoded_target)


def decode_existing_targets(apps, schema_editor):
    Sigil = apps.get_model("sigils", "Sigil")
    for sigil in Sigil.objects.only("pk", "target").iterator():
        decoded_target = decode_target(sigil.target)
        if decoded_target != sigil.target:
            Sigil.objects.filter(pk=sigil.pk).update(target=decoded_target)


class Migration(migrations.Migration):

    dependencies = [
        ("sigils", "0004_alter_userpreference_needs_image_font"),
    ]

    operations = [
        migrations.RunPython(encode_existing_targets, decode_existing_targets),
    ]
