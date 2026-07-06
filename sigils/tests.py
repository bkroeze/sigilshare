from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from hashlib import sha256

from .models import (
    Activation,
    GroupInvitation,
    GroupMembership,
    Sigil,
    SigilGroup,
    SigilShare,
    TargetGroup,
    UserPreference,
    encode_target,
)
from .obscure import obscure_target, replace_numbers


@override_settings(MEDIA_ROOT="/tmp/sigilshare-test-media")
class SigilWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", email="alice@example.com", password="pass")
        self.bob = User.objects.create_user(username="bob", email="bob@example.com", password="pass")

    def _image(self, name="sigil.png"):
        return SimpleUploadedFile(name, b"not-a-real-png", content_type="image/png")

    def _valid_image(self, name="sigil.gif"):
        return SimpleUploadedFile(
            name,
            b"GIF87a\x01\x00\x01\x00\x80\x01\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;",
            content_type="image/gif",
        )

    def test_status_transitions(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 10 customers")
        self.assertEqual(sigil.status, Sigil.Status.NEEDS_IMAGE)

        sigil.image = self._image()
        sigil.save()
        sigil.refresh_status()
        self.assertEqual(sigil.status, Sigil.Status.READY)

        Activation.objects.create(sigil=sigil, user=self.alice)
        sigil.refresh_from_db()
        self.assertEqual(sigil.status, Sigil.Status.ACTIVATED)

        sigil.mark_complete(Sigil.Resolution.SUCCESS)
        sigil.refresh_from_db()
        self.assertEqual(sigil.status, Sigil.Status.COMPLETE)

    def test_sigil_target_is_encoded_at_rest_and_decoded_on_read(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 10 customers")

        with connection.cursor() as cursor:
            cursor.execute("select target from sigils_sigil where id = %s", [sigil.pk])
            stored_target = cursor.fetchone()[0]

        self.assertEqual(stored_target, encode_target("Get 10 customers"))
        self.assertNotEqual(stored_target, "Get 10 customers")
        self.assertEqual(Sigil.objects.get(pk=sigil.pk).target, "Get 10 customers")

    def test_sigil_target_is_not_double_encoded_on_save(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")
        sigil.refresh_from_db()
        sigil.save()

        with connection.cursor() as cursor:
            cursor.execute("select target from sigils_sigil where id = %s", [sigil.pk])
            stored_target = cursor.fetchone()[0]

        self.assertEqual(stored_target, encode_target("Get customers"))
        self.assertEqual(Sigil.objects.get(pk=sigil.pk).target, "Get customers")

    def test_user_cannot_activate_same_sigil_twice(self):
        sigil = Sigil.objects.create(owner=self.alice, target="One", image=self._image())
        sigil.refresh_status()
        Activation.objects.create(sigil=sigil, user=self.bob)

        self.assertFalse(Sigil.activation_candidates_for(self.bob).filter(pk=sigil.pk).exists())

    def test_shared_group_sigil_appears_for_active_member(self):
        group = SigilGroup.objects.create(name="Lab", creator=self.alice)
        GroupMembership.objects.create(group=group, user=self.alice, status=GroupMembership.Status.ACTIVE)
        GroupMembership.objects.create(group=group, user=self.bob, status=GroupMembership.Status.ACTIVE)
        sigil = Sigil.objects.create(owner=self.alice, target="Shared", image=self._image())
        sigil.refresh_status()
        SigilShare.objects.create(sigil=sigil, group=group)

        self.assertTrue(Sigil.activation_candidates_for(self.bob).filter(pk=sigil.pk).exists())

    def test_invitation_requires_all_active_member_approvals(self):
        carol = get_user_model().objects.create_user(username="carol", email="carol@example.com", password="pass")
        group = SigilGroup.objects.create(name="Lab", creator=self.alice)
        GroupMembership.objects.create(group=group, user=self.alice, status=GroupMembership.Status.ACTIVE)
        GroupMembership.objects.create(group=group, user=self.bob, status=GroupMembership.Status.ACTIVE)

        invitation = GroupInvitation.objects.create(group=group, invited_user=carol, invited_by=self.alice)
        invitation.approve(self.alice)
        self.assertFalse(GroupMembership.objects.filter(group=group, user=carol, status=GroupMembership.Status.ACTIVE).exists())

        invitation.approve(self.bob)
        self.assertTrue(GroupMembership.objects.filter(group=group, user=carol, status=GroupMembership.Status.ACTIVE).exists())

    def test_detail_and_tracker_do_not_render_image_url(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Hidden image", image=self._image("hidden.png"))
        sigil.refresh_status()
        self.client.force_login(self.alice)

        detail = self.client.get(reverse("sigils:detail", args=[sigil.pk]))
        tracker = self.client.get(reverse("sigils:tracker"), {"status": "ready"})

        self.assertContains(detail, "Image attached")
        self.assertNotContains(detail, "hidden.png")
        self.assertContains(tracker, "Hidden image")
        self.assertNotContains(tracker, "hidden.png")

    def test_tracker_ignores_invalid_target_group_filter(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Invalid group filter")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:tracker"), {"status": "", "target_group": "abc"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, sigil.target)

    def test_group_invite_renders_username_or_email_field(self):
        group = SigilGroup.objects.create(name="Lab", creator=self.alice)
        GroupMembership.objects.create(group=group, user=self.alice, status=GroupMembership.Status.ACTIVE)
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:group_invite", args=[group.pk]))

        self.assertContains(response, 'name="username_or_email"')
        self.assertNotContains(response, 'name="user"')

    def test_login_renders_google_provider_entrypoint(self):
        response = self.client.get(reverse("account_login"))

        self.assertContains(response, "Continue with Google")
        self.assertContains(response, "/accounts/google/login/")

    def test_confirmation_accepts_geolocation(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Geo", image=self._image())
        sigil.refresh_status()
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:confirm_activation", args=[sigil.pk]),
            {
                "note": "done",
                "latitude": "45.000000",
                "longitude": "-122.000000",
                "accuracy_meters": "10.50",
                "continue": "0",
            },
        )

        self.assertRedirects(response, reverse("sigils:dashboard"))
        activation = Activation.objects.get(sigil=sigil, user=self.alice)
        self.assertEqual(activation.note, "done")
        self.assertEqual(str(activation.latitude), "45.000000")

    def test_dashboard_awaiting_form_card_opens_random_needs_image_detail(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Needs a vessel")
        self.client.force_login(self.alice)

        dashboard = self.client.get(reverse("sigils:dashboard"))

        random_url = reverse("sigils:random_needs_image")
        self.assertContains(dashboard, f'href="{random_url}"')
        response = self.client.get(random_url)
        self.assertRedirects(response, reverse("sigils:detail", args=[sigil.pk]))

    def test_dashboard_bestow_images_button_uses_random_needs_image_redirect(self):
        Sigil.objects.create(owner=self.alice, target="Needs a vessel")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:dashboard"))

        self.assertContains(response, f'<a class="btn" href="{reverse("sigils:random_needs_image")}">Bestow Images</a>')

    def test_random_needs_image_falls_back_to_list_when_none_are_eligible(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Already ready", image=self._image())
        sigil.refresh_status()
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:random_needs_image"))

        self.assertRedirects(response, reverse("sigils:needs_images"))

    def test_dashboard_ready_to_activate_card_links_to_activation_feed_when_nonzero(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Ready", image=self._image())
        sigil.refresh_status()
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:dashboard"))

        self.assertEqual(response.context["ready_count"], 1)
        self.assertContains(response, f'<a class="stat-card stat-card-link" href="{reverse("sigils:activation_feed")}">')

    def test_dashboard_zero_count_cards_remain_unlinked(self):
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:dashboard"))

        self.assertEqual(response.context["needs_image_count"], 0)
        self.assertEqual(response.context["ready_count"], 0)
        self.assertNotContains(response, f'<a class="stat-card stat-card-link" href="{reverse("sigils:random_needs_image")}">')
        self.assertNotContains(response, f'<a class="stat-card stat-card-link" href="{reverse("sigils:activation_feed")}">')

    def test_needs_images_defaults_to_original(self):
        Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:needs_images"))

        self.assertContains(response, "Get 1000 customers!")
        self.assertContains(response, "Original")
        self.assertEqual(response.context["mode"], UserPreference.NeedsImageViewMode.ORIGINAL)

    def test_needs_images_saves_obscured_preference(self):
        Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        self.client.force_login(self.alice)

        response = self.client.post(reverse("sigils:needs_images"), {"mode": UserPreference.NeedsImageViewMode.OBSCURED_OG})
        self.assertRedirects(response, reverse("sigils:needs_images"))

        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_view_mode, UserPreference.NeedsImageViewMode.OBSCURED_OG)
        response = self.client.get(reverse("sigils:needs_images"))
        self.assertNotContains(response, "Get 1000 customers!")

    def test_needs_images_saves_font_and_uppercase_preferences(self):
        Sigil.objects.create(owner=self.alice, target="Get customers")
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:needs_images"),
            {
                "mode": UserPreference.NeedsImageViewMode.ORIGINAL,
                "font": UserPreference.NeedsImageFont.THEBAN,
                "force_uppercase": "on",
            },
        )

        self.assertRedirects(response, reverse("sigils:needs_images"))
        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_font, UserPreference.NeedsImageFont.THEBAN)
        self.assertTrue(preferences.needs_image_force_uppercase)

        response = self.client.get(reverse("sigils:needs_images"))
        self.assertContains(response, "GET CUSTOMERS")
        self.assertContains(response, "font-theban")
        self.assertContains(response, "sigils/fonts/theban/Theban.ttf.woff")

    def test_needs_images_supports_celestial_font(self):
        Sigil.objects.create(owner=self.alice, target="Get customers")
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:needs_images"),
            {
                "mode": UserPreference.NeedsImageViewMode.ORIGINAL,
                "font": UserPreference.NeedsImageFont.CELESTIAL,
            },
        )

        self.assertRedirects(response, reverse("sigils:needs_images"))
        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_font, UserPreference.NeedsImageFont.CELESTIAL)
        response = self.client.get(reverse("sigils:needs_images"))
        self.assertContains(response, "font-celestial")
        self.assertContains(response, "sigils/fonts/celestial/Celestial-Bold.ttf.woff")

    def test_detail_uses_and_saves_display_preferences(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:detail", args=[sigil.pk]),
            {
                "display_preferences": "1",
                "mode": UserPreference.NeedsImageViewMode.ORIGINAL,
                "font": UserPreference.NeedsImageFont.ENOCHIAN,
                "force_uppercase": "on",
            },
        )

        self.assertRedirects(response, reverse("sigils:detail", args=[sigil.pk]))
        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_font, UserPreference.NeedsImageFont.ENOCHIAN)
        self.assertTrue(preferences.needs_image_force_uppercase)

        response = self.client.get(reverse("sigils:detail", args=[sigil.pk]))
        self.assertContains(response, "GET CUSTOMERS")
        self.assertContains(response, "font-enochian")

    def test_hash_mode_displays_original_target_hash_and_resets_font(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        UserPreference.objects.create(
            user=self.alice,
            needs_image_font=UserPreference.NeedsImageFont.THEBAN,
        )
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:detail", args=[sigil.pk]),
            {
                "display_preferences": "1",
                "mode": UserPreference.NeedsImageViewMode.HASH_8,
            },
        )

        self.assertRedirects(response, reverse("sigils:detail", args=[sigil.pk]))
        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_view_mode, UserPreference.NeedsImageViewMode.HASH_8)
        self.assertEqual(preferences.needs_image_font, UserPreference.NeedsImageFont.DEFAULT)

        response = self.client.get(reverse("sigils:detail", args=[sigil.pk]))
        self.assertContains(response, sha256(b"Get 1000 customers!").hexdigest()[:8])
        self.assertContains(response, "font-default")

    def test_hash_mode_does_not_force_default_after_user_changes_font(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        UserPreference.objects.create(
            user=self.alice,
            needs_image_view_mode=UserPreference.NeedsImageViewMode.HASH_10,
        )
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:detail", args=[sigil.pk]),
            {
                "display_preferences": "1",
                "font": UserPreference.NeedsImageFont.CELESTIAL,
            },
        )

        self.assertRedirects(response, reverse("sigils:detail", args=[sigil.pk]))
        preferences = UserPreference.objects.get(user=self.alice)
        self.assertEqual(preferences.needs_image_view_mode, UserPreference.NeedsImageViewMode.HASH_10)
        self.assertEqual(preferences.needs_image_font, UserPreference.NeedsImageFont.CELESTIAL)

    def test_hash_mode_remaps_limited_font_hex_to_supported_letters(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        UserPreference.objects.create(
            user=self.alice,
            needs_image_view_mode=UserPreference.NeedsImageViewMode.HASH_12,
            needs_image_font=UserPreference.NeedsImageFont.THEBAN,
        )
        self.client.force_login(self.alice)
        raw_hash = sha256(b"Get 1000 customers!").hexdigest()[18:30]
        mapped_hash = raw_hash.upper().translate(str.maketrans("0123456789ABCDEF", "ABCDEFGHIJKLMNOP"))
        unique_mapped_hash = "".join(dict.fromkeys(mapped_hash))

        response = self.client.get(reverse("sigils:detail", args=[sigil.pk]))

        self.assertContains(response, unique_mapped_hash)
        self.assertNotContains(response, mapped_hash)
        self.assertNotContains(response, raw_hash)
        self.assertLess(len(unique_mapped_hash), len(mapped_hash))
        self.assertContains(response, "font-theban")

    def test_hash_mode_keeps_raw_hex_for_default_font(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get 1000 customers!")
        UserPreference.objects.create(
            user=self.alice,
            needs_image_view_mode=UserPreference.NeedsImageViewMode.HASH_12,
            needs_image_font=UserPreference.NeedsImageFont.DEFAULT,
        )
        self.client.force_login(self.alice)
        raw_hash = sha256(b"Get 1000 customers!").hexdigest()[18:30]

        response = self.client.get(reverse("sigils:detail", args=[sigil.pk]))

        self.assertContains(response, raw_hash)
        self.assertContains(response, "font-default")

    def test_sigil_defaults_to_no_group_for_owner(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")

        sigil.refresh_from_db()
        self.assertEqual(sigil.target_group.name, TargetGroup.DEFAULT_NAME)
        self.assertEqual(sigil.target_group.user, self.alice)

    def test_bulk_create_can_create_new_target_group(self):
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:bulk_create"),
            {
                "targets": "Get customers\nLaunch newsletter",
                "target_group": str(TargetGroup.default_for(self.alice).pk),
                "new_target_group": "Launch",
            },
        )

        self.assertRedirects(response, reverse("sigils:needs_images"))
        group = TargetGroup.objects.get(user=self.alice, name="Launch")
        self.assertEqual(Sigil.objects.filter(owner=self.alice, target_group=group).count(), 2)

    def test_owner_can_update_target_group_from_detail(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")
        group = TargetGroup.objects.create(user=self.alice, name="Launch")
        TargetGroup.objects.create(user=self.bob, name="Bob Group")
        self.client.force_login(self.alice)

        detail = self.client.get(reverse("sigils:detail", args=[sigil.pk]))
        self.assertContains(detail, TargetGroup.DEFAULT_NAME)
        self.assertContains(detail, "Launch")
        self.assertNotContains(detail, "Bob Group")

        response = self.client.post(
            reverse("sigils:detail", args=[sigil.pk]),
            {
                "target_group_update": "1",
                "target_group": str(group.pk),
            },
        )

        self.assertRedirects(response, reverse("sigils:detail", args=[sigil.pk]))
        sigil.refresh_from_db()
        self.assertEqual(sigil.target_group, group)

    def test_shared_viewer_cannot_update_target_group_from_detail(self):
        group = SigilGroup.objects.create(name="Lab", creator=self.alice)
        GroupMembership.objects.create(group=group, user=self.alice, status=GroupMembership.Status.ACTIVE)
        GroupMembership.objects.create(group=group, user=self.bob, status=GroupMembership.Status.ACTIVE)
        sigil = Sigil.objects.create(owner=self.alice, target="Shared", image=self._image())
        bob_target_group = TargetGroup.objects.create(user=self.bob, name="Bob Group")
        SigilShare.objects.create(sigil=sigil, group=group)
        self.client.force_login(self.bob)

        response = self.client.post(
            reverse("sigils:detail", args=[sigil.pk]),
            {
                "target_group_update": "1",
                "target_group": str(bob_target_group.pk),
            },
        )

        self.assertEqual(response.status_code, 403)
        sigil.refresh_from_db()
        self.assertEqual(sigil.target_group.name, TargetGroup.DEFAULT_NAME)

    def test_group_detail_renders_pending_invitations(self):
        carol = get_user_model().objects.create_user(username="carol", email="carol@example.com", password="pass")
        group = SigilGroup.objects.create(name="Lab", creator=self.alice)
        GroupMembership.objects.create(group=group, user=self.alice, status=GroupMembership.Status.ACTIVE)
        GroupMembership.objects.create(group=group, user=self.bob, status=GroupMembership.Status.ACTIVE)
        invitation = GroupInvitation.objects.create(group=group, invited_user=carol, invited_by=self.alice)
        invitation.approve(self.alice)
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:group_detail", args=[group.pk]))

        self.assertContains(response, "Awaiting Approval")
        self.assertContains(response, "carol")
        self.assertContains(response, "1 / 2 approvals")

    def test_attach_image_uses_and_saves_display_preferences(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:attach_image", args=[sigil.pk]),
            {
                "display_preferences": "1",
                "mode": UserPreference.NeedsImageViewMode.ORIGINAL,
                "font": UserPreference.NeedsImageFont.CELESTIAL,
            },
        )

        self.assertRedirects(response, reverse("sigils:attach_image", args=[sigil.pk]))
        response = self.client.get(reverse("sigils:attach_image", args=[sigil.pk]))
        self.assertContains(response, "Get customers")
        self.assertContains(response, "font-celestial")

    def test_image_confirmation_uses_display_preferences(self):
        sigil = Sigil.objects.create(owner=self.alice, target="Get customers")
        UserPreference.objects.create(
            user=self.alice,
            needs_image_view_mode=UserPreference.NeedsImageViewMode.OBSCURED_OG,
            needs_image_font=UserPreference.NeedsImageFont.CELESTIAL,
        )
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("sigils:attach_image", args=[sigil.pk]),
            {"image": self._valid_image()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The Bond Is Made")
        self.assertContains(response, "font-celestial")
        self.assertContains(response, "sigil-display-title")
        self.assertNotContains(response, "Get customers")

    def test_needs_images_defaults_to_default_font_without_uppercase(self):
        Sigil.objects.create(owner=self.alice, target="Get customers")
        self.client.force_login(self.alice)

        response = self.client.get(reverse("sigils:needs_images"))

        self.assertEqual(response.context["font"], UserPreference.NeedsImageFont.DEFAULT)
        self.assertFalse(response.context["force_uppercase"])
        self.assertContains(response, "font-default")

    def test_replace_numbers_writes_numbers_as_words(self):
        self.assertEqual(replace_numbers("Get 1000 customers by 21 days"), "Get one thousand customers by twenty one days")

    def test_obscured_og_removes_vowels_repeat_characters_spacing_and_punctuation(self):
        result = obscure_target("Get 1000 customers!", UserPreference.NeedsImageViewMode.OBSCURED_OG)

        self.assertTrue(set(result).issubset(set("gtnhdscrm")))
        self.assertEqual(len(result), len(set(result)))
        self.assertNotRegex(result, r"[aeiou\s\d!]")

    def test_obscured_output_is_not_stable(self):
        outputs = {obscure_target("Get 1000 customers!", UserPreference.NeedsImageViewMode.OBSCURED_BK) for _ in range(20)}

        self.assertGreater(len(outputs), 1)

    def test_obscured_bk_keeps_dollar_pound_and_hash_signs(self):
        result = obscure_target("Win $1000, £500, and #1 ranking!", UserPreference.NeedsImageViewMode.OBSCURED_BK)

        self.assertIn("$", result)
        self.assertIn("£", result)
        self.assertIn("#", result)
        self.assertNotIn(",", result)
        self.assertNotIn("!", result)

    def test_hash_modes_use_raw_target_and_requested_length(self):
        target = "Win 1000 #1 spots!"
        digest = sha256(target.encode("utf-8")).hexdigest()

        self.assertEqual(obscure_target(target, UserPreference.NeedsImageViewMode.HASH_8), digest[:8])
        self.assertEqual(obscure_target(target, UserPreference.NeedsImageViewMode.HASH_10), digest[8:18])
        self.assertEqual(obscure_target(target, UserPreference.NeedsImageViewMode.HASH_12), digest[18:30])
