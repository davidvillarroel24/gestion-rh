"""
Núcleo compartido por todos los módulos (proyectos, licencias…):
usuarios con su alcance, catálogos que crecen con el uso, entidades y personas.

Los catálogos no se precargan (salvo unidades y tipos de fuente): se crean
desde los formularios a medida que se usan. Cada valor guarda una `clave`
normalizada única, así que "Cochabamba" y "COCHABAMBA " no pueden coexistir.
"""

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from simple_history.models import HistoricalRecords

from .texto import normalizar, similitud

UMBRAL_PARECIDO = 0.8


class Catalogo(models.Model):
    nombre = models.CharField(max_length=120)
    clave = models.CharField(max_length=120, unique=True, editable=False)
    activo = models.BooleanField(default=True, help_text="Desactivar en lugar de borrar: los registros que lo usan se conservan.")

    history = HistoricalRecords(inherit=True)

    # Campos que delimitan dónde no puede repetirse un nombre (vacío = en todo el catálogo).
    # Ver CatalogoPorUnidad.
    campos_ambito = ()

    class Meta:
        abstract = True
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = " ".join(self.nombre.split())
        self.clave = normalizar(self.nombre)
        super().save(*args, **kwargs)

    def ambito(self):
        return {f"{campo}_id": getattr(self, f"{campo}_id") for campo in self.campos_ambito}

    def clean(self):
        clave = normalizar(self.nombre)
        if not clave:
            raise ValidationError({"nombre": "El nombre no puede quedar vacío."})
        repetido = type(self).objects.filter(clave=clave, **self.ambito()).exclude(pk=self.pk).first()
        if repetido:
            raise ValidationError({"nombre": f"Ya existe «{repetido.nombre}»."})

    @classmethod
    def parecidos(cls, nombre, excluir_pk=None, limite=5, **ambito):
        """Valores existentes que se parecen a `nombre` (para avisar antes de crear uno nuevo)."""
        clave = normalizar(nombre)
        candidatos = []
        for obj in cls.objects.filter(**ambito).exclude(pk=excluir_pk):
            puntaje = similitud(clave, obj.clave)
            if puntaje >= UMBRAL_PARECIDO:
                candidatos.append((puntaje, obj))
        candidatos.sort(key=lambda par: -par[0])
        return [obj for _, obj in candidatos[:limite]]


class Unidad(Catalogo):
    """Unidad organizacional de la Secretaría (Riego, Residuos Sólidos, Forestación…)."""

    class Meta(Catalogo.Meta):
        verbose_name = "unidad"
        verbose_name_plural = "unidades"


class CatalogoPorUnidad(Catalogo):
    """Catálogo propio de cada unidad: el mismo nombre puede existir en Riego y en Residuos."""

    unidad = models.ForeignKey(Unidad, on_delete=models.PROTECT, related_name="+")
    clave = models.CharField(max_length=120, editable=False)

    campos_ambito = ("unidad",)

    class Meta(Catalogo.Meta):
        abstract = True
        constraints = [
            models.UniqueConstraint(fields=["unidad", "clave"], name="%(app_label)s_%(class)s_unico_por_unidad"),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.unidad})" if self.unidad_id else self.nombre


class TipoFuente(Catalogo):
    """Origen del financiamiento: Externo, Gobernación, Municipio."""

    class Meta(Catalogo.Meta):
        verbose_name = "tipo de fuente"
        verbose_name_plural = "tipos de fuente"


class TipoDocumento(Catalogo):
    class Meta(Catalogo.Meta):
        verbose_name = "tipo de documento"
        verbose_name_plural = "tipos de documento"


class TipoEvento(Catalogo):
    """Para la bitácora: cambio de estado, observación, paralización, ampliación de plazo…"""

    class Meta(Catalogo.Meta):
        verbose_name = "tipo de evento"
        verbose_name_plural = "tipos de evento"


class Entidad(Catalogo):
    """Quien financia o ejecuta: la Gobernación, un GAM (con su municipio) o un financiador externo."""

    tipo_fuente = models.ForeignKey(TipoFuente, on_delete=models.PROTECT, related_name="entidades")
    municipio = models.ForeignKey(
        "territorio.Municipio", on_delete=models.PROTECT, null=True, blank=True, related_name="entidades",
        help_text="Solo para gobiernos municipales (contraparte municipal).",
    )

    class Meta(Catalogo.Meta):
        verbose_name = "entidad"
        verbose_name_plural = "entidades"


class Persona(models.Model):
    """Representantes legales, consultores, contactos. Puede haber homónimos: no se fuerza unicidad por nombre."""

    nombre = models.CharField(max_length=150)
    ci = models.CharField("CI", max_length=20, unique=True, null=True, blank=True)
    telefono = models.CharField(max_length=40, blank=True)
    correo = models.EmailField(blank=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "persona"
        verbose_name_plural = "personas"
        ordering = ["nombre"]

    def __str__(self):
        # La CI no se muestra completa en listas ni selectores: solo se reconoce por sus últimos dígitos.
        return f"{self.nombre} (CI ***{self.ci[-3:]})" if self.ci else self.nombre

    def save(self, *args, **kwargs):
        self.nombre = " ".join(self.nombre.split())
        self.ci = (self.ci or "").strip() or None
        super().save(*args, **kwargs)


class Usuario(AbstractUser):
    """
    Usuario del sistema. El ROL viene de su grupo (ver core/roles.py); el ALCANCE,
    de las unidades y municipios asignados acá (ver core/alcance.py).
    """

    unidades = models.ManyToManyField(Unidad, blank=True, related_name="usuarios",
                                      help_text="Para técnicos de unidad: unidades que gestiona.")
    municipios = models.ManyToManyField("territorio.Municipio", blank=True, related_name="usuarios",
                                        help_text="Para encargados municipales: municipios que atiende.")
    # Quién lo creó: solo él (o un superusuario) lo gestiona y le restablece la contraseña.
    creado_por = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, editable=False,
                                   related_name="usuarios_creados", verbose_name="creado por")
    debe_cambiar_clave = models.BooleanField(
        "debe cambiar la contraseña", default=False,
        help_text="Al ingresar se le pide una contraseña nueva (usuarios nuevos y contraseñas restablecidas).")

    # Verificación en dos pasos (TOTP). El secreto nunca va al historial de cambios.
    totp_secreto = models.CharField(max_length=64, blank=True, editable=False)
    totp_activo = models.BooleanField("verificación en dos pasos", default=False, editable=False)
    totp_ultimo_paso = models.BigIntegerField(default=0, editable=False,
                                              help_text="Último código usado: no se acepta dos veces.")

    history = HistoricalRecords(
        excluded_fields=["password", "last_login", "totp_secreto", "totp_activo", "totp_ultimo_paso"],
        m2m_fields=[unidades, municipios])

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def __str__(self):
        return self.get_full_name() or self.username


class Acceso(models.Model):
    """Auditoría de accesos: ingresos, salidas, intentos fallidos y cambios de contraseña (con IP y navegador)."""

    INGRESO, SALIDA, FALLIDO = "ingreso", "salida", "fallido"
    CAMBIO_CLAVE, CLAVE_RESTABLECIDA, SESION_CERRADA = "cambio_clave", "clave_restablecida", "sesion_cerrada"
    DOS_PASOS_ACTIVADO, DOS_PASOS_DESACTIVADO = "dos_pasos_on", "dos_pasos_off"
    CUENTA_DESACTIVADA, CUENTA_REACTIVADA = "cuenta_desactivada", "cuenta_reactivada"
    EVENTOS = [(INGRESO, "Ingreso"), (SALIDA, "Salida"), (FALLIDO, "Intento fallido"),
               (CAMBIO_CLAVE, "Cambió su contraseña"), (CLAVE_RESTABLECIDA, "Contraseña restablecida"),
               (SESION_CERRADA, "Sesión cerrada por un administrador"),
               (DOS_PASOS_ACTIVADO, "Activó la verificación en dos pasos"),
               (DOS_PASOS_DESACTIVADO, "Desactivó la verificación en dos pasos"),
               (CUENTA_DESACTIVADA, "Cuenta desactivada"), (CUENTA_REACTIVADA, "Cuenta reactivada")]

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    evento = models.CharField(max_length=20, choices=EVENTOS)
    usuario = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name="accesos")
    nombre_usuario = models.CharField("usuario escrito", max_length=150, blank=True,
                                      help_text="Lo que se escribió al ingresar (sirve para los intentos fallidos).")
    actor = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                              help_text="Quién restableció la contraseña o cerró la sesión.")
    ip = models.GenericIPAddressField(null=True, blank=True)
    navegador = models.CharField(max_length=300, blank=True)
    sesion = models.CharField(max_length=40, blank=True, db_index=True)
    motivo = models.CharField(max_length=300, blank=True, help_text="Por qué se desactivó o reactivó la cuenta (D41).")

    class Meta:
        verbose_name = "acceso"
        verbose_name_plural = "accesos"
        ordering = ["-fecha"]
        indexes = [models.Index(fields=["usuario", "-fecha"])]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y %H:%M} {self.get_evento_display()} {self.nombre_usuario}"


def validar_tamano_logo(archivo):
    if archivo.size > 2 * 1024 * 1024:
        raise ValidationError("El logotipo no puede pasar de 2 MB.")


class Logo(models.Model):
    """Logotipos institucionales para las salidas (imagen exportada del mapa). Se suben desde el visor
    (Reportes → Logotipos) o desde la administración."""

    nombre = models.CharField(max_length=80)
    imagen = models.FileField(
        upload_to="logos/",
        validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp"]), validar_tamano_logo],
        help_text="PNG (mejor con fondo transparente), JPG o WEBP, hasta 2 MB.")
    orden = models.PositiveSmallIntegerField(default=0, help_text="De izquierda a derecha, el menor primero.")
    activo = models.BooleanField(default=True, help_text="Solo los activos se ofrecen al exportar.")

    class Meta:
        verbose_name = "logotipo"
        verbose_name_plural = "logotipos"
        ordering = ["orden", "nombre"]

    def __str__(self):
        return self.nombre
