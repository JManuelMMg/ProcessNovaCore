from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import Q

from .models import Category, Product, ProductPresentation
from .profiles import ordered_unit_choices
from .services import barcode_in_use
from .units import UNIT_CHOICES, QuantityError, parse_quantity

INPUT = 'field'


def _not_negative(value):
    if value is not None and value < 0:
        raise forms.ValidationError('No puede ser negativo.')
    return value


def _check_barcode_text(code):
    """La caja descarta al escanear los códigos con caracteres no imprimibles."""
    if code and not code.isprintable():
        raise forms.ValidationError('El código de barras tiene caracteres no válidos.')


def _has_inventory(product) -> bool:
    """Con existencias o historial, cambiar la unidad base alteraría su significado."""
    return product.movements.exists() or product.stocks.filter(
        ~Q(quantity=0) | ~Q(reserved_quantity=0),
    ).exists()


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'description', 'parent', 'default_unit']
        labels = {
            'name': 'Nombre',
            'description': 'Descripción',
            'parent': 'Categoría padre',
            'default_unit': 'Unidad sugerida (opcional)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': INPUT, 'placeholder': 'Ej: Bebidas, Electrónica...'}),
            'description': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
            'parent': forms.Select(attrs={'class': INPUT}),
            'default_unit': forms.Select(attrs={'class': INPUT}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        self.fields['parent'].required = False
        self.fields['parent'].empty_label = '— Sin categoría padre —'
        self.fields['default_unit'].choices = [('', 'Sin sugerencia'), *UNIT_CHOICES]
        if organization:
            self.fields['parent'].queryset = Category.objects.for_org(organization)


class CategorySelect(forms.Select):
    """Selector de categoría que lleva en cada opción la unidad que sugiere."""

    # {id de categoría en texto: código de unidad}; lo llena cada formulario.
    units: dict[str, str] = {}

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs,
        )
        unit = self.units.get(str(getattr(value, 'value', value)))
        if unit:
            option['attrs']['data-unit'] = unit
        return option


class ProductForm(forms.ModelForm):
    # Texto: los decimales que admite dependen de la unidad base elegida.
    initial_stock = forms.CharField(
        max_length=20, initial='0', required=False,
        label='Stock inicial en sucursal',
        widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'decimal'}),
    )
    new_category_name = forms.CharField(
        max_length=255, required=False,
        label='O crear categoría nueva',
        widget=forms.TextInput(attrs={
            'class': INPUT,
            'placeholder': 'Escribe el nombre de una categoría nueva',
            'id': 'new-category-name',
        }),
    )

    class Meta:
        model = Product
        fields = [
            'name', 'sku', 'barcode', 'description', 'base_unit', 'price', 'cost',
            'is_taxable', 'tax_rate', 'category',
        ]
        labels = {
            'name': 'Nombre',
            'sku': 'SKU',
            'barcode': 'Código de barras',
            'description': 'Descripción',
            'category': 'Categoría',
            'base_unit': 'Unidad base',
            'price': 'Precio de venta (con IVA)',
            'cost': 'Costo',
            'is_taxable': 'Causa impuesto',
            'tax_rate': 'Tasa de impuesto (%)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': INPUT}),
            'sku': forms.TextInput(attrs={'class': INPUT}),
            'barcode': forms.TextInput(attrs={'class': INPUT, 'id': 'barcode-field'}),
            'description': forms.Textarea(attrs={'class': INPUT, 'rows': 3}),
            'price': forms.NumberInput(attrs={'class': INPUT, 'step': '0.01', 'min': '0'}),
            'cost': forms.NumberInput(attrs={'class': INPUT, 'step': '0.01', 'min': '0'}),
            'is_taxable': forms.CheckboxInput(attrs={'class': 'check'}),
            'tax_rate': forms.NumberInput(attrs={
                'class': INPUT, 'step': '0.01', 'min': '0', 'max': '100',
            }),
            'category': CategorySelect(attrs={'class': INPUT, 'id': 'id_category'}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        self.fields['category'].required = False
        self.fields['category'].empty_label = '— Seleccionar categoría —'
        if organization:
            categories = Category.objects.for_org(organization)
            self.fields['category'].queryset = categories
            self.fields['category'].widget.units = {
                str(pk): unit
                for pk, unit in categories.exclude(default_unit='').values_list('pk', 'default_unit')
            }
            self.fields['base_unit'].choices = ordered_unit_choices(organization.business_types)
        for field in self.fields.values():
            if hasattr(field.widget, 'attrs') and 'class' not in field.widget.attrs:
                field.widget.attrs['class'] = INPUT
        self.base_unit_locked = bool(self.instance.pk) and _has_inventory(self.instance)
        if self.base_unit_locked:
            # Solo se ofrece la actual; si llega otra, clean_base_unit lo explica.
            unit = self.instance.unit
            self.fields['base_unit'].widget.choices = [(unit.code, unit.label)]

    def clean_base_unit(self):
        base_unit = self.cleaned_data['base_unit']
        if self.base_unit_locked and base_unit != self.instance.base_unit:
            raise forms.ValidationError(
                'No se puede cambiar la unidad base de un producto con stock o movimientos.'
            )
        return base_unit

    def clean_sku(self):
        sku = self.cleaned_data.get('sku')
        others = Product.objects.for_org(self.organization).exclude(pk=self.instance.pk)
        if sku and others.filter(sku=sku).exists():
            raise forms.ValidationError('Ya existe un producto con este SKU.')
        return sku

    def clean_barcode(self):
        # Sin código se guarda NULL, que no choca con la restricción de unicidad.
        code = self.cleaned_data.get('barcode') or None
        _check_barcode_text(code)
        # Los códigos de sus propias presentaciones los revisa el formset.
        if barcode_in_use(self.organization, code, exclude_product=self.instance):
            raise forms.ValidationError(
                'Este código de barras ya lo usa otro producto o presentación.'
            )
        return code

    def clean_price(self):
        return _not_negative(self.cleaned_data.get('price'))

    def clean_cost(self):
        return _not_negative(self.cleaned_data.get('cost'))

    def clean_tax_rate(self):
        rate = _not_negative(self.cleaned_data.get('tax_rate'))
        if rate is not None and rate > 100:
            raise forms.ValidationError('La tasa no puede pasar de 100.')
        return rate

    def _clean_initial_stock(self, cleaned):
        raw = (cleaned.get('initial_stock') or '').strip() or '0'
        base_unit = cleaned.get('base_unit')
        # Al editar no se usa; sin unidad válida ya hay un error que mostrar.
        if self.instance.pk or not base_unit:
            return
        try:
            is_zero = Decimal(raw.replace(',', '.')).is_zero()
        except InvalidOperation:
            is_zero = False
        try:
            cleaned['initial_stock'] = Decimal('0') if is_zero else parse_quantity(raw, base_unit)
        except QuantityError as error:
            self.add_error('initial_stock', str(error))

    def clean(self):
        cleaned = super().clean()
        self._clean_initial_stock(cleaned)
        category = cleaned.get('category')
        new_name = cleaned.get('new_category_name', '').strip()
        if not category and not new_name:
            pass  # categoría opcional
        elif new_name and category:
            raise forms.ValidationError(
                'Selecciona una categoría existente O escribe una nueva, no ambas.'
            )
        return cleaned


class PresentationForm(forms.ModelForm):
    class Meta:
        model = ProductPresentation
        fields = ['name', 'factor', 'barcode', 'price', 'is_active']
        labels = {
            'name': 'Nombre',
            'factor': 'Contiene (unidades base)',
            'barcode': 'Código de barras',
            'price': 'Precio (con IVA)',
            'is_active': 'Activa',
        }
        widgets = {
            'name': forms.TextInput(attrs={
                'class': INPUT, 'placeholder': 'Ej: Caja 24, Bulto 50 kg',
                'list': 'presentation-names',
            }),
            'factor': forms.NumberInput(attrs={'class': INPUT, 'step': '0.001', 'min': '0.001'}),
            'barcode': forms.TextInput(attrs={'class': INPUT}),
            'price': forms.NumberInput(attrs={
                'class': INPUT, 'step': '0.01', 'min': '0', 'placeholder': 'Automático',
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'check'}),
        }

    def clean_barcode(self):
        code = self.cleaned_data.get('barcode', '')
        _check_barcode_text(code)
        return code

    def clean_price(self):
        return _not_negative(self.cleaned_data.get('price'))


class BasePresentationFormSet(forms.BaseInlineFormSet):
    """Presentaciones de un producto. `instance` debe traer su organización.

    Se valida después de ProductForm, que deja en `instance` la unidad y el código nuevos.
    """

    def __init__(self, *args, instance, **kwargs):
        super().__init__(
            *args, instance=instance,
            queryset=ProductPresentation.objects.for_org(instance.organization), **kwargs,
        )

    def clean(self):
        super().clean()
        product = self.instance
        # Django ignora en silencio un id ajeno: aquí se rechaza.
        if any(form.instance.pk is None for form in self.initial_forms):
            raise forms.ValidationError(
                'Una presentación no pertenece a este producto. Recarga la página.'
            )

        own_codes = {product.barcode.lower()} if product.barcode else set()
        if product.pk:
            # Las que no vienen en el envío conservan su código.
            others = self.get_queryset().exclude(
                pk__in=[form.instance.pk for form in self.initial_forms],
            ).exclude(barcode='').values_list('barcode', flat=True)
            stored = {code.lower() for code in others}
            if own_codes & stored:
                raise forms.ValidationError(
                    'El código de barras del producto ya lo usa una presentación.'
                )
            own_codes |= stored

        unit = product.unit
        for form in self.forms:
            data = getattr(form, 'cleaned_data', {})
            factor = data.get('factor')
            if factor and not unit.decimals and factor != factor.to_integral_value():
                form.add_error('factor', f'La unidad {unit.label} solo admite cantidades enteras.')
            code = data.get('barcode')
            if not code:
                continue
            if code.lower() in own_codes:
                form.add_error('barcode', 'Este código de barras está repetido en este producto.')
            elif barcode_in_use(product.organization, code, exclude_product=product):
                form.add_error(
                    'barcode', 'Este código de barras ya lo usa otro producto o presentación.',
                )
            own_codes.add(code.lower())

    def save_new(self, form, commit=True):
        form.instance.organization = self.instance.organization
        return super().save_new(form, commit=commit)


# Sin borrado: una presentación que ya no se vende se desactiva.
PresentationFormSet = forms.inlineformset_factory(
    Product, ProductPresentation, form=PresentationForm, formset=BasePresentationFormSet,
    extra=0, can_delete=False,
)
