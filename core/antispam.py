"""Límite de envíos para los formularios públicos."""
from functools import wraps

from django.shortcuts import render
from django_ratelimit.core import is_ratelimited


def client_ip(group, request):
    """La IP de quien envía: detrás del proxy de Render, REMOTE_ADDR es la del proxy."""
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return forwarded.split(',')[0].strip() or request.META.get('REMOTE_ADDR', '')


def limit_posts(group, rate, key=client_ip):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method == 'POST' and is_ratelimited(
                    request, group=group, key=key, rate=rate, increment=True):
                return render(request, '429.html', status=429)
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
