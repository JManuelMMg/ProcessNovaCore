import re
import uuid
from decimal import ROUND_HALF_UP, Decimal
from xml.etree.ElementTree import Element, SubElement, tostring
from django.db import transaction
from django.utils import timezone

from apps.inventory.units import UNITS

CENT = Decimal('0.01')
MILLIONTH = Decimal('0.000001')


def _fmt(value):
    return f"{Decimal(value):.2f}"


def generate_cfdi_xml(invoice, organization):
    """Genera XML CFDI 4.0 (estructura base, listo para timbrado con PAC).

    SubTotal es la suma de los importes antes de descuentos. Los descuentos de
    venta (invoice.discount, con impuesto incluido) solo van en el Descuento del
    comprobante: no se reparten entre conceptos para no cambiar el IVA vendido.
    El SAT exige que ese Descuento sea la suma de los de los conceptos, así que
    una factura con descuento de venta requiere revisión antes de usar un PAC.
    """
    items = list(invoice.items.order_by('pk'))
    line_discounts = sum((item.discount for item in items), Decimal('0'))
    discount = line_discounts + invoice.discount
    root = Element('cfdi:Comprobante', {
        'xmlns:cfdi': 'http://www.sat.gob.mx/cfd/4',
        'xmlns:xsi': 'http://www.w3.org/2001/XMLSchema-instance',
        'Version': '4.0',
        'Serie': invoice.serie,
        'Folio': str(invoice.folio),
        'Fecha': invoice.date.isoformat() + 'T12:00:00',
        'SubTotal': _fmt(invoice.subtotal + line_discounts),
        **({'Descuento': _fmt(discount)} if discount else {}),
        'Total': _fmt(invoice.total),
        'Moneda': 'MXN',
        'TipoDeComprobante': invoice.tipo_comprobante,
        'Exportacion': '01',
        'MetodoPago': invoice.metodo_pago,
        'FormaPago': invoice.forma_pago,
        'LugarExpedicion': organization.codigo_postal,
    })

    emisor = SubElement(root, 'cfdi:Emisor', {
        'Rfc': organization.rfc,
        'Nombre': organization.razon_social,
        'RegimenFiscal': organization.regimen_fiscal,
    })

    receptor_rfc = invoice.customer.rfc or 'XAXX010101000'
    receptor = SubElement(root, 'cfdi:Receptor', {
        'Rfc': receptor_rfc,
        'Nombre': invoice.customer.name,
        'UsoCFDI': invoice.uso_cfdi,
        'DomicilioFiscalReceptor': organization.codigo_postal,
        'RegimenFiscalReceptor': '616',
    })

    conceptos = SubElement(root, 'cfdi:Conceptos')
    # Base e importe por tasa; los conceptos sin impuesto no generan traslado.
    traslados_por_tasa = {}
    for item in items:
        if item.tax_rate > 0:
            base, importe = traslados_por_tasa.get(item.tax_rate, (0, 0))
            traslados_por_tasa[item.tax_rate] = (base + item.subtotal, importe + item.tax_amount)
        SubElement(conceptos, 'cfdi:Concepto', {
            'ClaveProdServ': item.clave_prod_serv,
            'Cantidad': f'{item.quantity:.3f}',
            'ClaveUnidad': item.clave_unidad,
            'Descripcion': item.description[:1000],
            'ValorUnitario': f'{item.unit_price:.6f}',
            'Importe': _fmt(item.subtotal + item.discount),
            **({'Descuento': _fmt(item.discount)} if item.discount else {}),
            'ObjetoImp': '02' if item.tax_rate > 0 else '01',
        })

    if traslados_por_tasa:
        impuestos = SubElement(root, 'cfdi:Impuestos', {
            'TotalImpuestosTrasladados': _fmt(invoice.tax),
        })
        traslados = SubElement(impuestos, 'cfdi:Traslados')
        for tasa, (base, importe) in sorted(traslados_por_tasa.items()):
            SubElement(traslados, 'cfdi:Traslado', {
                'Base': _fmt(base),
                'Impuesto': '002',
                'TipoFactor': 'Tasa',
                'TasaOCuota': f'{tasa / 100:.6f}',
                'Importe': _fmt(importe),
            })

    xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(root, encoding='unicode')
    return xml_str


def stamp_cfdi(invoice, organization):
    """
    Simula timbrado CFDI generando UUID y XML.
    En producción, enviar xml a un PAC (Finkok, SW Sapien, etc.).
    """
    if not invoice.items.exists():
        raise ValueError('La factura no tiene conceptos')

    xml = generate_cfdi_xml(invoice, organization)
    cfdi_uuid = str(uuid.uuid4()).upper()

    invoice.xml_content = xml
    invoice.cfdi_uuid = cfdi_uuid
    invoice.cfdi_status = 'stamped'
    invoice.status = 'stamped'
    invoice.stamped_at = timezone.now()
    invoice.save()

    return {
        'uuid': cfdi_uuid,
        'xml': xml,
        'stamped_at': invoice.stamped_at.isoformat(),
    }


def _unit_key(item):
    """Clave de unidad SAT de lo vendido en una línea de venta."""
    if item.presentation_id:
        # El nombre es texto libre: "Caja", "Cajas con 12"...
        return 'XBX' if re.match(r'\s*cajas?\b', item.unit_label, re.IGNORECASE) else 'H87'
    unit = UNITS.get(item.unit_label) or UNITS.get(item.product.base_unit)
    return unit.sat_key if unit else 'H87'


def _amounts_without_tax(item):
    """(precio unitario, descuento) sin impuesto que explican el subtotal de la línea."""
    discount = item.discount_amount
    if item.price_includes_tax and discount:
        gross_with_tax = item.subtotal + item.tax_amount + discount
        gross = (gross_with_tax * 100 / (100 + item.tax_rate)).quantize(CENT, rounding=ROUND_HALF_UP)
        discount = gross - item.subtotal
    unit_price = (item.subtotal + discount) / item.quantity
    return unit_price.quantize(MILLIONTH, rounding=ROUND_HALF_UP), discount


@transaction.atomic
def create_invoice_from_sale(sale, customer, organization):
    """Factura con los mismos importes que la venta, al centavo.

    Es atómica: si algo falla no queda la factura a medias ni se gasta su folio.
    """
    from .models import Invoice, InvoiceItem

    last = Invoice.objects.filter(organization=organization).order_by('-folio').first()
    folio = (last.folio + 1) if last else 1
    number = f"{organization.rfc[:3].upper()}-{folio:06d}"

    payment = sale.payments.first()
    forma_pago_map = {
        'cash': '01',
        'card_debit': '04',
        'card_credit': '04',
        'transfer': '03',
        'spei': '03',
        'check': '02',
        'loyalty_points': '99',
        'credit_note': '17',
    }

    invoice = Invoice.objects.create(
        organization=organization,
        sale=sale,
        customer=customer,
        number=number,
        folio=folio,
        date=timezone.now().date(),
        forma_pago=forma_pago_map.get(payment.method if payment else 'cash', '01'),
        metodo_pago='PUE',
        uso_cfdi='G03',
        discount=sale.discount + sale.coupon_discount + sale.loyalty_discount,
    )

    # Una línea en cero (posible en pedidos) no es un concepto facturable.
    for item in sale.items.select_related('product').exclude(quantity=0).order_by('pk'):
        unit_price, discount = _amounts_without_tax(item)
        InvoiceItem.objects.create(
            organization=organization,
            invoice=invoice,
            product=item.product,
            description=item.product.name,
            quantity=item.quantity,
            unit_label=item.unit_label or item.product.base_unit,
            clave_unidad=_unit_key(item),
            unit_price=unit_price,
            discount=discount,
            subtotal=item.subtotal,
            tax_rate=item.tax_rate,
            tax_amount=item.tax_amount,
            fixed_amounts=True,
        )

    if sale.shipping_cost > 0:
        InvoiceItem.objects.create(
            organization=organization,
            invoice=invoice,
            description='Envío',
            clave_unidad='E48',  # Unidad de servicio.
            unit_price=sale.shipping_cost,
            subtotal=sale.shipping_cost,
            tax_rate=Decimal('0'),
            fixed_amounts=True,
        )

    invoice.calculate_totals()
    return invoice
