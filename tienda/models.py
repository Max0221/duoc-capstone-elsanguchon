from django.db import models
from django.db import models
import json
from datetime import time, timedelta
from django.utils import timezone

class Categoria(models.Model):
    nombre = models.CharField(max_length=100)
    orden = models.PositiveIntegerField(default=1)

    def __str__(self):
        return self.nombre
    

class Producto(models.Model):
    categoria = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True, blank=True, related_name='productos')
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True, null=True)
    precio = models.IntegerField()
    imagen = models.ImageField(upload_to='productos/', blank=True, null=True)
    disponible = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre
    
class Promocion(models.Model):
    nombre = models.CharField(max_length=120)
    descripcion = models.TextField(blank=True, null=True)
    productos = models.ManyToManyField(Producto, blank=True)
    precio = models.IntegerField()
    imagen = models.ImageField(upload_to='promociones/', blank=True, null=True)
    disponible = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre

from django.utils import timezone

class Pedido(models.Model):
    ESTADOS = [
        ('nuevo', 'Nuevo'),
        ('aceptado', 'En Preparación'),
        ('listo', 'Listo para Retiro'),
        ('completado', 'Completado'),
    ]

    numero_orden = models.CharField(max_length=20, unique=True, null=True, blank=True)
    numero_cliente = models.IntegerField(null=True, blank=True)
    correo_cliente = models.EmailField(blank=True, null=True)
    payment_id = models.CharField(max_length=100, unique=True)
    productos_json = models.TextField()
    total = models.IntegerField(default=0)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='nuevo')
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    comentarios = models.TextField(blank=True, null=True)
    tiempo_estimado = models.PositiveIntegerField(default=15)

    def save(self, *args, **kwargs):
        if self.estado != 'pendiente_pago':
            hoy = timezone.localtime().date()
            prefijo_fecha = hoy.strftime('%y%m%d')  # Ej: 261207

            if not self.numero_orden:
                ultimo_hoy = Pedido.objects.filter(
                    numero_orden__startswith=f"{prefijo_fecha}-"
                ).order_by('-numero_orden').first()

                if ultimo_hoy:
                    ultimo_num = int(ultimo_hoy.numero_orden.split('-')[1])
                    siguiente = ultimo_num + 1
                else:
                    siguiente = 1

                self.numero_orden = f"{prefijo_fecha}-{siguiente:03d}"
                if not self.numero_cliente:
                    self.numero_cliente = siguiente

        super().save(*args, **kwargs)

    def get_productos(self):
        return json.loads(self.productos_json)

    def __str__(self):
        return f"Orden #{self.numero_orden} - Cliente #{self.numero_cliente}"



class ConfiguracionLocal(models.Model):
    ESTADOS_LOCAL = [
        ('abierto', 'Abierto'),
        ('pausado', 'Pausado'),
        ('cerrado', 'Cerrado'),
    ]
    estado_manual = models.CharField(max_length=15, choices=ESTADOS_LOCAL, default='abierto')
    usar_horario = models.BooleanField(default=True)
    hora_apertura = models.TimeField(default=time(12, 0))
    hora_cierre = models.TimeField(default=time(23, 30))
    
    tiempo_base_minutos = models.PositiveIntegerField(default=15)
    minutos_extra_lote = models.PositiveIntegerField(default=5)
    pedidos_por_lote = models.PositiveIntegerField(default=3)
    max_pedidos_activos = models.PositiveIntegerField(default=10)

    @classmethod
    def obtener(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj

    def calcular_estado_operativo(self):
        activos = Pedido.objects.filter(estado__in=['nuevo', 'aceptado']).count()
        lotes = activos // max(1, self.pedidos_por_lote)
        tiempo_estimado = self.tiempo_base_minutos + (lotes * self.minutos_extra_lote)
        
        ahora = timezone.localtime().time()
        fuera_de_horario = False
        if self.usar_horario:
            if self.hora_apertura <= self.hora_cierre:
                fuera_de_horario = not (self.hora_apertura <= ahora <= self.hora_cierre)
            else:
                # Por si cierra después de medianoche (ej. 18:00 a 02:00)
                fuera_de_horario = not (ahora >= self.hora_apertura or ahora <= self.hora_cierre)

        bloqueado_por_capacidad = activos >= self.max_pedidos_activos

        if self.estado_manual == 'cerrado' or fuera_de_horario:
            estado_final = 'cerrado'
            puede_pedir = False
        elif self.estado_manual == 'pausado' or bloqueado_por_capacidad:
            estado_final = 'pausado'
            puede_pedir = False
        else:
            estado_final = 'abierto'
            puede_pedir = True

        return {
            'activos': activos,
            'tiempo_estimado': tiempo_estimado,
            'estado_final': estado_final,      # 'abierto', 'pausado', 'cerrado'
            'estado_manual': self.estado_manual,
            'usar_horario': self.usar_horario,
            'hora_apertura': self.hora_apertura.strftime('%H:%M'),
            'hora_cierre': self.hora_cierre.strftime('%H:%M'),
            'tiempo_base_minutos': self.tiempo_base_minutos,
            'pedidos_por_lote': self.pedidos_por_lote,
            'minutos_extra_lote': self.minutos_extra_lote,
            'max_pedidos_activos': self.max_pedidos_activos,
            'puede_pedir': puede_pedir,
        }
    
    

class ConfiguracionLocal(models.Model):
    ESTADOS_LOCAL = [
        ('abierto', 'Abierto'),
        ('pausado', 'Pausado'),
        ('cerrado', 'Cerrado'),
    ]
    estado_manual = models.CharField(max_length=15, choices=ESTADOS_LOCAL, default='abierto')
    pausado_hasta = models.DateTimeField(blank=True, null=True)
    
    usar_horario = models.BooleanField(default=False)  # Desactivado por defecto para que mandes tú
    hora_apertura = models.TimeField(default=time(12, 0))
    hora_cierre = models.TimeField(default=time(23, 30))
    
    tiempo_base_minutos = models.PositiveIntegerField(default=15)
    minutos_extra_lote = models.PositiveIntegerField(default=5)
    pedidos_por_lote = models.PositiveIntegerField(default=3)
    max_pedidos_activos = models.PositiveIntegerField(default=10)

    @classmethod
    def obtener(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj

    def calcular_estado_operativo(self):
        ahora_dt = timezone.now()

        # Si estaba pausado con temporizador y ya pasó la hora, vuelve solo a 'abierto'
        if self.estado_manual == 'pausado' and self.pausado_hasta and ahora_dt >= self.pausado_hasta:
            self.estado_manual = 'abierto'
            self.pausado_hasta = None
            self.save()

        activos = Pedido.objects.filter(estado__in=['nuevo', 'aceptado']).count()
        lotes = activos // max(1, self.pedidos_por_lote)
        tiempo_estimado = self.tiempo_base_minutos + (lotes * self.minutos_extra_lote)

        ahora_hora = timezone.localtime().time()
        fuera_de_horario = False
        if self.usar_horario:
            if self.hora_apertura <= self.hora_cierre:
                fuera_de_horario = not (self.hora_apertura <= ahora_hora <= self.hora_cierre)
            else:
                fuera_de_horario = not (ahora_hora >= self.hora_apertura or ahora_hora <= self.hora_cierre)

        bloqueado_por_capacidad = activos >= self.max_pedidos_activos

        if self.estado_manual == 'cerrado' or fuera_de_horario:
            estado_final = 'cerrado'
            puede_pedir = False
        elif self.estado_manual == 'pausado' or bloqueado_por_capacidad:
            estado_final = 'pausado'
            puede_pedir = False
        else:
            estado_final = 'abierto'
            puede_pedir = True

        hora_reanudacion = None
        if self.estado_manual == 'pausado' and self.pausado_hasta:
            hora_reanudacion = timezone.localtime(self.pausado_hasta).strftime('%H:%M')

        return {
            'activos': activos,
            'tiempo_estimado': tiempo_estimado,
            'estado_final': estado_final,
            'estado_manual': self.estado_manual,
            'hora_reanudacion': hora_reanudacion,
            'usar_horario': self.usar_horario,
            'hora_apertura': self.hora_apertura.strftime('%H:%M'),
            'hora_cierre': self.hora_cierre.strftime('%H:%M'),
            'tiempo_base_minutos': self.tiempo_base_minutos,
            'pedidos_por_lote': self.pedidos_por_lote,
            'minutos_extra_lote': self.minutos_extra_lote,
            'max_pedidos_activos': self.max_pedidos_activos,
            'puede_pedir': puede_pedir,
        }