from django.apps import AppConfig


class OauthBridgeConfig(AppConfig):
    name = 'oauth_bridge'
    verbose_name = 'OAuth2 provider schema bridge'
    default_auto_field = 'django.db.models.AutoField'
