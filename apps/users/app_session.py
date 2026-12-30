"""App instalada en PC o Android: no pide entrar de nuevo mientras se use."""

APP_COOKIE = 'pn_app'  # la pone static/js/pn-app.js
APP_SESSION_AGE = 60 * 60 * 24 * 30  # 30 días sin uso


class AppSessionMiddleware:
    """Da 30 días a la sesión abierta en la app instalada. Va después de AuthenticationMiddleware.

    Se revisa en cada petición: si un guardado atrasado devuelve la sesión al plazo corto,
    la siguiente lo repara. Se hace al responder, para incluir la propia petición de entrada.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = request.user
        if user.is_authenticated:
            long = request.session.get_expiry_age() == APP_SESSION_AGE
            # Las cuentas de soporte ven datos de otros: conservan la sesión corta.
            if user.is_staff or user.is_superuser:
                if long:
                    request.session.set_expiry(None)
            elif not long and request.COOKIES.get(APP_COOKIE) == '1':
                request.session.set_expiry(APP_SESSION_AGE)
        return response
