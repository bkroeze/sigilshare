from django.urls import path

from . import views

app_name = "sigils"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("sigils/bulk/", views.bulk_create, name="bulk_create"),
    path("sigils/needs-images/", views.needs_images, name="needs_images"),
    path("sigils/needs-images/random/", views.random_needs_image, name="random_needs_image"),
    path("sigils/<int:pk>/", views.sigil_detail, name="detail"),
    path("sigils/<int:pk>/image/", views.attach_image, name="attach_image"),
    path("sigils/<int:pk>/complete/", views.complete_sigil, name="complete"),
    path("sigils/<int:pk>/share/", views.share_sigil, name="share"),
    path("activate/", views.activation_feed, name="activation_feed"),
    path("activate/<int:pk>/confirm/", views.confirm_activation, name="confirm_activation"),
    path("groups/", views.groups, name="groups"),
    path("groups/new/", views.group_new, name="group_new"),
    path("groups/<int:pk>/", views.group_detail, name="group_detail"),
    path("groups/<int:pk>/invite/", views.group_invite, name="group_invite"),
    path("invitations/<int:pk>/approve/", views.approve_invitation, name="approve_invitation"),
    path("tracker/", views.tracker, name="tracker"),
    path("reports/leaderboards/", views.leaderboards, name="leaderboards"),
]
