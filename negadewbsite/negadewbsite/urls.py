"""
URL configuration for negadewbsite project.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from accounts.admin_site import negade_admin_site
from accounts import views as accounts_views

from . import views

urlpatterns = [
    path('admin/', negade_admin_site.urls),
    path('accounts/login/', accounts_views.login_view, name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('captcha/', accounts_views.captcha_image, name='captcha_image'),
    path('accounts/register/', views.register, name='register'),
    path('', include('accounts.urls')),
    re_path(r'^health/?$', views.health, name='health'),
    re_path(r'^v1/models/?$', views.models, name='models'),
    path('', include('store.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
