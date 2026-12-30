"""Nombres en español de los apartados y campos de la consola de soporte.

Se ponen al arrancar el servidor web (`config/wsgi.py`) y no en los modelos: así no hacen
falta migraciones y los comandos como `migrate` no ven cambios. Los textos del tema van en `locale/`.
"""
from django.apps import apps

APPS = {
    'users': 'Negocios y usuarios', 'inventory': 'Productos', 'crm': 'Clientes', 'finance': 'Finanzas',
    'logistics': 'Envíos', 'hr': 'Empleados', 'ai_engine': 'Asistente IA', 'notifications': 'Avisos',
    'auditlog': 'Registro de cambios',
}

MODELS = {
    'auditlog.LogEntry': ('cambio registrado', 'cambios registrados'),
    'users.Organization': ('negocio', 'negocios'), 'users.Role': ('rol', 'roles'),
    'users.Membership': ('acceso por negocio', 'accesos por negocio'),
    'users.UserInvitation': ('invitación', 'invitaciones'), 'users.AuditLog': ('movimiento de usuario', 'movimientos de usuarios'),
    'users.Session': ('sesión', 'sesiones'),
    'inventory.Warehouse': ('almacén', 'almacenes'), 'inventory.Location': ('ubicación', 'ubicaciones'),
    'inventory.Category': ('categoría', 'categorías'), 'inventory.Product': ('producto', 'productos'),
    'inventory.Stock': ('existencia', 'existencias'), 'inventory.Batch': ('lote', 'lotes'),
    'inventory.StockMovement': ('movimiento de inventario', 'movimientos de inventario'),
    'inventory.Supplier': ('proveedor', 'proveedores'),
    'inventory.SupplierProduct': ('producto de proveedor', 'productos de proveedores'),
    'inventory.PurchaseOrder': ('compra', 'compras'),
    'crm.Segment': ('segmento', 'segmentos'), 'crm.Lead': ('prospecto', 'prospectos'),
    'crm.Customer': ('cliente', 'clientes'), 'crm.Opportunity': ('oportunidad', 'oportunidades'),
    'crm.Campaign': ('campaña', 'campañas'), 'crm.Interaction': ('contacto con cliente', 'contactos con clientes'),
    'finance.Account': ('cuenta', 'cuentas'), 'finance.JournalEntry': ('asiento contable', 'asientos contables'),
    'finance.TaxConfiguration': ('impuesto', 'impuestos'), 'finance.Budget': ('presupuesto', 'presupuestos'),
    'finance.Invoice': ('factura', 'facturas'), 'finance.Income': ('ingreso', 'ingresos'),
    'finance.Expense': ('gasto', 'gastos'), 'finance.Payment': ('pago', 'pagos'),
    'logistics.Carrier': ('paquetería', 'paqueterías'), 'logistics.Zone': ('zona', 'zonas'),
    'logistics.ShippingRate': ('tarifa de envío', 'tarifas de envío'), 'logistics.Route': ('ruta', 'rutas'),
    'logistics.Package': ('paquete', 'paquetes'), 'logistics.Shipment': ('envío', 'envíos'),
    'logistics.DeliveryProof': ('comprobante de entrega', 'comprobantes de entrega'),
    'logistics.Order': ('pedido', 'pedidos'),
    'hr.Department': ('departamento', 'departamentos'), 'hr.Position': ('puesto', 'puestos'),
    'hr.Employee': ('empleado', 'empleados'), 'hr.Attendance': ('asistencia', 'asistencias'),
    'hr.LeaveRequest': ('solicitud de permiso', 'solicitudes de permiso'),
    'hr.Benefit': ('prestación', 'prestaciones'),
    'hr.EmployeeBenefit': ('prestación de empleado', 'prestaciones de empleados'),
    'hr.PerformanceReview': ('evaluación', 'evaluaciones'), 'hr.Payroll': ('nómina', 'nóminas'),
    'ai_engine.Conversation': ('conversación', 'conversaciones'), 'ai_engine.Message': ('mensaje', 'mensajes'),
    'ai_engine.Forecast': ('pronóstico', 'pronósticos'), 'ai_engine.Anomaly': ('anomalía', 'anomalías'),
    'ai_engine.Recommendation': ('recomendación', 'recomendaciones'),
    'notifications.NotificationTemplate': ('plantilla de aviso', 'plantillas de avisos'),
    'notifications.NotificationPreference': ('preferencia de aviso', 'preferencias de avisos'),
    'notifications.Notification': ('aviso', 'avisos'),
    'sales.LoyaltyProgram': ('programa de puntos', 'programas de puntos'),
    'sales.CustomerLoyalty': ('puntos de cliente', 'puntos de clientes'), 'sales.Coupon': ('cupón', 'cupones'),
    'sales.CommissionPlan': ('plan de comisiones', 'planes de comisiones'),
    'sales.SalesReport': ('reporte de ventas', 'reportes de ventas'), 'sales.Sale': ('venta', 'ventas'),
    'sales.SaleItem': ('producto vendido', 'productos vendidos'),
    'sales.SalesPayment': ('pago de venta', 'pagos de ventas'), 'sales.Refund': ('devolución', 'devoluciones'),
}

# Un mismo nombre de campo significa lo mismo en todos los modelos.
FIELDS = """
account=cuenta; account_number=número de cuenta; achieved=logrado; action=acción; action_taken=atendida;
actor=quién; actor_email=correo de quién; actual_close_date=cierre real; actual_delivery=entrega real;
additional_data=datos adicionales; address=dirección; alerts=alertas; allowances=apoyos; amount=monto;
api_key=clave de API; api_url=dirección de API; applicable_categories=categorías que aplican;
applicable_products=productos que aplican; approved_at=aprobado el; approved_by=aprobado por;
areas_for_improvement=áreas por mejorar; assigned_to=asignado a; attempts=intentos;
available_quantity=cantidad disponible; avatar=foto; average_order_value=venta promedio; balance=saldo;
bank_account=cuenta bancaria; bank_name=banco; barcode=código de barras; base_cost=costo base;
base_quantity=cantidad en unidad base; base_salary=sueldo base; base_unit=unidad base; batch=lote;
batch_number=número de lote; benefit=prestación; bio=acerca de; birth_date=fecha de nacimiento;
bonuses=bonos; branch=sucursal; budget=presupuesto; business_types=giros; campaign=campaña;
cancel_reason=motivo de cancelación; cancelled_at=cancelado el; cancelled_by=cancelado por;
card_last4=últimos 4 de la tarjeta; carrier=paquetería; category=categoría; cfdi_status=estado del CFDI;
cfdi_uuid=UUID del CFDI; change_amount=cambio; changes=cambios; channel=canal; check_in=entrada;
check_out=salida; cities=ciudades; city=ciudad; clabe=CLABE; client_key=clave del aparato; code=código;
codigo_postal=código postal; comments=comentarios; commission_amount=comisión;
commission_plan=plan de comisiones; commissions=comisiones; company=empresa; company_name=razón social;
contact_email=correo de contacto; contact_name=persona de contacto; contact_phone=teléfono de contacto;
content=contenido; content_description=contenido; conversation=conversación; conversions=conversiones;
cost=costo; cost_per_kg=costo por kilo; cost_price=costo; coupon=cupón; coupon_discount=descuento del cupón;
created_at=creado; created_by=creado por; credit=abono; credit_amount=a crédito; credit_limit=límite de crédito;
criteria=criterios; currency=moneda; curp=CURP; custom_role=rol a la medida; customer=cliente;
daily_salary=sueldo diario; data=datos; date=fecha; days=días; debit=cargo; declared_value=valor declarado;
default_unit=unidad por defecto; delivered_at=entregado el; delivery_attempts=intentos de entrega;
department=departamento; description=descripción; detected_at=detectada el; device_info=aparato;
dimensions=medidas; discount=descuento; discount_amount=descuento; distance_km=distancia en km;
driver_name=chofer; driver_phone=teléfono del chofer; due_date=vence; email=correo;
email_enabled=por correo; email_verified_at=correo verificado el;
emergency_contact_name=contacto de emergencia; emergency_contact_phone=teléfono de emergencia;
emergency_contact_relationship=parentesco; employee=empleado; employee_contribution=aporta el empleado;
employer_contribution=aporta la empresa; end_date=termina; ends_at=termina; error_message=error;
estimated_delivery=entrega estimada; estimated_hours=horas estimadas; expected_close_date=cierre esperado;
expected_delivery=entrega esperada; expense=gasto; expiration=vencimiento; expires_at=vence;
expiry_date=caducidad; finance_alerts=avisos de finanzas; first_name=nombre; fixed_amount=monto fijo;
folio=folio; forma_pago=forma de pago; gender=género; generated_by=generado por; goals=objetivos;
gross_salary=sueldo bruto; height=alto; hire_date=fecha de ingreso; hr_alerts=avisos de personal;
html_content=contenido HTML; image=imagen; imss=IMSS; in_app_enabled=dentro de la app;
infonavit=Infonavit; initial_balance=saldo inicial; insurance_amount=seguro; inventory_alerts=avisos de inventario;
invited_by=invitado por; invoice=factura; ip_address=dirección IP; isr=ISR; is_active=activo;
is_main=principal; is_preferred=preferido; is_recurring=se repite; is_returned=devuelto; is_system=del sistema;
is_taxable=lleva impuesto; joined_at=ingresó; language=idioma; last_activity_at=última actividad;
last_active_at=última actividad; last_login_agent=navegador del último acceso; last_login_ip=IP del último acceso;
last_name=apellidos; last_purchase_date=última compra; last_restocked=último surtido; lead=prospecto;
lead_time_days=días de entrega; leads_generated=prospectos; length=largo; level=nivel; lifetime_value=total comprado;
link=enlace; link_id=folio del cobro; link_url=enlace de pago; location=ubicación; logo=logotipo;
loyalty_discount=descuento por puntos; loyalty_points_earned=puntos ganados; loyalty_points_redeemed=puntos usados;
manager=encargado; manufacture_date=fabricación; marital_status=estado civil; marketing_emails=correos de promociones;
max_discount_amount=descuento máximo; max_quantity=máximo; max_weight=peso máximo; message=mensaje;
metadata=datos extra; method=método; metodo_pago=método de pago; middle_name=segundo apellido;
min_order_value=compra mínima; min_points_to_redeem=puntos mínimos para canjear; min_quantity=mínimo;
min_sale_amount=venta mínima; min_weight=peso mínimo; mobile=celular; mobile_phone=celular; model_name=apartado;
name=nombre; net_salary=sueldo neto; notes=notas; nss=NSS; number=número; object_id=registro; object_pk=registro;
object_repr=descripción del registro; opportunity=oportunidad; order=pedido; order_updates=avisos de pedidos;
organization=negocio; origin=origen; other_deductions=otras deducciones; overall_rating=calificación;
overtime_hours=horas extra; overtime_pay=pago de horas extra; package=paquete; paid_amount=pagado;
paid_on=pagado el; parent=categoría padre; payment_date=fecha de pago; payment_frequency=frecuencia de pago;
payment_terms=condiciones de pago; percentage=porcentaje; period=periodo; period_end=hasta; period_start=desde;
permissions=permisos; personal_email=correo personal; phone=teléfono; photo=foto; plan=plan;
points_balance=puntos disponibles; points_expiration_days=días para que venzan los puntos;
points_per_peso=puntos por peso; position=puesto; presentation=presentación; price=precio;
price_includes_tax=precio con impuesto; priority=prioridad; probability=probabilidad; product=producto;
program=programa; purchase_price=precio de compra; push_enabled=notificaciones; qr_code=código QR;
quantity=cantidad; quantity_after=cantidad después; quantity_before=cantidad antes; rate=tasa;
razon_social=razón social; read_at=leído el; reason=motivo; receipt=comprobante; recipient_name=quien recibe;
recurrence_interval=cada cuánto; redemption_rate=valor del punto; reference=referencia; refund_method=forma de devolución;
refunded_amount=devuelto; regimen_fiscal=régimen fiscal; regular_hours=horas normales; related_data=datos relacionados;
related_id=folio relacionado; related_type=tipo relacionado; remote_port=puerto; reorder_point=punto de pedido;
request_method=tipo de solicitud; request_path=página; requested_amount=importe pedido; reserved_quantity=cantidad apartada;
resolved=resuelta; resolved_at=resuelta el; returned_quantity=cantidad devuelta; revenue=ingresos;
review_date=fecha de evaluación; reviewer=evaluó; rfc=RFC; role=rol; route=ruta; salary=sueldo;
sale=venta; sales_by_branch=ventas por sucursal; sales_by_category=ventas por categoría;
sales_by_salesperson=ventas por vendedor; sales_reminders=recordatorios de venta; salesperson=vendedor;
scheduled_at=programado para; score=puntuación; segment=segmento; sent_at=enviado el; serialized_data=datos guardados;
serie=serie; service_type=tipo de servicio; session_key=clave de sesión; shipment=envío; shipping_address=dirección de envío;
shipping_city=ciudad de envío; shipping_cost=costo de envío; shipping_phone=teléfono de envío; shipping_state=estado de envío;
shipping_zip_code=código postal de envío; signature=firma; sku=SKU; sms_enabled=por SMS; source=origen; stage=etapa;
stamped_at=timbrada el; start_date=inicia; starts_at=inicia; state=estado; states=estados; status=estado;
status_message=detalle del estado; stock=existencia; stops=paradas; strengths=fortalezas; subject=asunto;
subtotal=subtotal; supplier=proveedor; supplier_sku=clave del proveedor; target_audience=público; tax=impuesto;
tax_amount=impuesto; tax_id=RFC; tax_rate=tasa de impuesto; template=plantilla; termination_date=fecha de baja;
ticket_settings=diseño del ticket; tiers=escalones; times_used=veces usado; timestamp=fecha y hora; timezone=zona horaria;
tipo_comprobante=tipo de comprobante; title=título; tool_call_id=folio de la herramienta; tool_name=herramienta;
tool_result=resultado; top_customers=mejores clientes; top_products=productos más vendidos; total=total;
total_budget=presupuesto total; total_deductions=deducciones; total_discounts=descuentos; total_orders=pedidos;
total_points_earned=puntos ganados; total_points_redeemed=puntos usados; total_refunds=devoluciones;
total_sales=ventas totales; total_spent=gastado; total_taxes=impuestos; tracking_number=número de guía;
transaction_id=folio de transacción; two_factor_enabled=verificación en dos pasos; two_factor_secret=clave de dos pasos;
type=tipo; unit_factor=equivalencia; unit_label=unidad; unit_price=precio unitario; updated_at=actualizado;
usage_limit=usos máximos; usage_per_customer=usos por cliente; user=usuario; user_agent=navegador; uso_cfdi=uso del CFDI;
value=valor; variables=variables; vehicle=vehículo; vehicle_plate=placas; volume=volumen; warehouse=almacén;
website=sitio web; weight=peso; whatsapp_enabled=por WhatsApp; width=ancho; worked_days=días trabajados;
xml_content=XML; zip_code=código postal; zip_codes=códigos postales; zone=zona
"""
NAMES = dict(pair.strip().split('=', 1) for pair in FIELDS.split(';'))


def apply():
    for label, name in APPS.items():
        apps.get_app_config(label).verbose_name = name
    for model in apps.get_models():
        meta = model._meta
        if meta.label in MODELS:
            meta.verbose_name, meta.verbose_name_plural = MODELS[meta.label]
        for field in [*meta.fields, *meta.many_to_many]:
            # Solo los que no traen ya un nombre puesto en el modelo.
            if field.name in NAMES and field.verbose_name == field.name.replace('_', ' '):
                field.verbose_name = NAMES[field.name]
    # Columnas calculadas de las listas.
    for label, attribute, name in (('hr.Employee', 'full_name', 'nombre'),
                                   ('hr.Attendance', 'worked_hours', 'horas trabajadas')):
        member = apps.get_model(label).__dict__[attribute]
        getattr(member, 'fget', member).short_description = name
