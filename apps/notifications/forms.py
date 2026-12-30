from django import forms

INPUT = 'field'


class ComposeEmailForm(forms.Form):
    to = forms.EmailField(label='Para', widget=forms.EmailInput(attrs={'class': INPUT, 'placeholder': 'destinatario@ejemplo.com'}))
    subject = forms.CharField(label='Asunto', max_length=255, widget=forms.TextInput(attrs={'class': INPUT, 'placeholder': 'Asunto'}))
    body = forms.CharField(label='Mensaje', widget=forms.Textarea(attrs={'class': INPUT, 'rows': 10, 'placeholder': 'Escribe tu mensaje...'}))
