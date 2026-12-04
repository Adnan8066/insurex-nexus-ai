from django.contrib import admin
from django.urls import path, include
from common.files import serve_protected_file
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.db import DatabaseError, connection
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView


def health_check(request):
    return JsonResponse({'status': 'ok'})


def readiness_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({'status': 'unavailable', 'database': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ok', 'database': 'ok'})


urlpatterns = [
    path('api/health/', health_check, name='health'),
    path('api/health/ready/', readiness_check, name='readiness'),
    path('', RedirectView.as_view(url='/api/v1/schema/swagger-ui/', permanent=False), name='home'),
    path('admin/', admin.site.urls),
    
    # API Schema
    path('api/v1/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/v1/schema/swagger-ui/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/v1/schema/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    
    # API v1 Endpoints
    path('api/v1/auth/', include('apps.accounts.urls')),
    path('api/v1/customers/', include('apps.customers.urls')),
    path('api/v1/policies/', include('apps.policies.urls')),
    path('api/v1/vehicles/', include('apps.vehicles.urls')),
    path('api/v1/claims/', include('apps.claims.urls')),
    path('api/v1/assessments/', include('apps.assessments.urls')),
    path('api/v1/workforce/', include('apps.assessments.workforce_urls')),
    path('api/v1/investigations/', include('apps.investigations.urls')),
    path('api/v1/settlements/', include('apps.settlements.urls')),
    path('api/v1/audit/', include('apps.auditlog.urls')),
    path('api/v1/notifications/', include('apps.notifications.urls')),
    path('api/v1/analytics/', include('apps.analytics.urls')),
    path('api/v1/ai/', include('apps.assessments.ai_urls')),
    # Uploaded files, through short-lived signed links only (common/files.py).
    path('api/v1/files/<str:token>/', serve_protected_file, name='protected-file'),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
