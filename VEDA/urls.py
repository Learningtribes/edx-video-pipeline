import os
import sys

sys.path.append(os.path.abspath(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.local')

# pep8: disable=E402
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, re_path as url
from django.views.generic import RedirectView
from django.views.static import serve
from rest_framework import routers

from VEDA_OS01 import transcripts, views

router = routers.DefaultRouter()

router.register(r'courses', views.CourseViewSet)
router.register(r'videos', views.VideoViewSet)
router.register(r'encodes', views.EncodeViewSet)
router.register(r'urls', views.URLViewSet)

urlpatterns = [
    url(r'^admin/', admin.site.urls),
    url(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
    url(r'^$', RedirectView.as_view(url='/heartbeat/', permanent=False)),
    # API
    url(r'^login/', views.user_login),
    url(r'^accounts/login/$', auth_views.LoginView.as_view()),
    url(r'^accounts/logout/$', auth_views.LogoutView.as_view()),
    url(r'^o/', include('oauth2_provider.urls', namespace='oauth2_provider')),
    url(r'^api/', include(router.urls)),
    # Transcript credentials handler view
    url(
        r'^api/transcript_credentials/$',
        views.TranscriptCredentialsView.as_view(),
        name='transcript_credentials'
    ),
    url(r'^api-auth/', include('rest_framework.urls', namespace='rest_framework')),
    # Cheap auth server
    url(r'^veda_auth/', views.token_auth),
    url(
        r'^cielo24/transcript_completed/(?P<token>[\w]+)$',
        transcripts.Cielo24CallbackHandlerView.as_view(),
        name='cielo24_transcript_completed'
    ),
    # 3PlayMedia callback handler view
    url(
        r'^3playmedia/transcripts/handle/(?P<token>[\w]+)$',
        transcripts.ThreePlayMediaCallbackHandlerView.as_view(),
        name='3play_media_callback'
    ),
    url(
        r'^heartbeat/$',
        views.heartbeat,
        name='heartbeat'
    ),
]
