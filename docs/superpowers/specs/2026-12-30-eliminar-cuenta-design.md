# Eliminar cuenta (diseño aprobado, 2026-12-30)

Para qué: que cada persona pueda irse sola (lo exige Google Play) y saber por qué se van.

## Reglas
- Empleado, encargado o un administrador cuando hay otro: se borra su acceso al momento; las
  ventas quedan sin su nombre.
- Único administrador: se elimina el negocio. Queda bloqueado al instante y se borra a los
  **7 días**. Antes de eso, soporte puede recuperarlo.
- Confirmación: contraseña (y el nombre del negocio si se elimina). Sin contraseña (Google):
  enlace por correo.
- Al eliminar se pide calificación de 1 a 5, motivo y comentario (opcionales, para no trabar la baja).
- Los pagos del plan se copian al registro de la baja antes de borrar (obligación fiscal).
- El superadministrador ve en su panel las bajas, el promedio, el reparto de calificaciones,
  los motivos y los comentarios.
- Página pública `/eliminar-cuenta/` con las instrucciones (enlace que pide Google Play).

## Alternativas
30 días de gracia (propuesta) o borrado inmediato; el usuario eligió 7 días.
El borrado a los 7 días corre con las visitas al sitio (no hay tarea programada en Render) y
también con `manage.py purge_deleted_accounts`.
