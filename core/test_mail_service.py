"""El correo no puede colgar la petición: gunicorn la corta y la persona ve un error 500."""
import socket
import threading

from django.test import SimpleTestCase, override_settings

from core.mail_service import send_email


class MailTimeoutTests(SimpleTestCase):
    def test_a_server_that_never_answers_gives_up(self):
        silent = socket.socket()
        silent.bind(('127.0.0.1', 0))
        silent.listen()
        self.addCleanup(silent.close)
        errors = []

        def send():
            try:
                send_email('persona@example.test', 'Asunto', 'Cuerpo')
            except OSError as error:
                errors.append(error)

        with override_settings(EMAIL_HOST='127.0.0.1', EMAIL_PORT=silent.getsockname()[1], EMAIL_TIMEOUT=1,
                               EMAIL_HOST_USER='a@example.test', EMAIL_HOST_PASSWORD='x'):
            thread = threading.Thread(target=send, daemon=True)
            thread.start()
            thread.join(10)
        self.assertFalse(thread.is_alive(), 'el envío sigue colgado')
        self.assertEqual(len(errors), 1)
