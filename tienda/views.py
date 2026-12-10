# ==============================================================================
# IMPORTACIONES GENERALES Y DE DJANGO
# ==============================================================================
import csv  # Permite generar y escribir archivos CSV compatibles con Excel
import json  # Permite leer y construir datos en formato JSON (carrito, APIs, AJAX)
import os  # Acceso a variables de entorno del sistema
from datetime import datetime, time, timedelta  # Manejo de fechas, horas y rangos de tiempo
import mercadopago  # SDK oficial de Mercado Pago para crear preferencias y consultar pagos

from django.conf import settings  # Acceso a las configuraciones del proyecto (claves, correos, etc.)
from django.utils import timezone  # Manejo de fecha y hora respetando la zona horaria de Chile
from django.core.mail import send_mail  # Función nativa de Django para enviar correos SMTP (Brevo)
from django.shortcuts import render, redirect, get_object_or_404  # Utilidades para vistas y redirecciones
from django.contrib.auth import authenticate, login, logout  # Sistema nativo de autenticación de sesiones
from django.contrib.auth.models import User  # Tabla nativa de usuarios (auth_user) en la base de datos
from django.contrib.admin.views.decorators import staff_member_required  # Bloquea vistas para que solo entren Admins (is_staff=True)
from django.http import JsonResponse, HttpResponse  # Respuestas JSON para APIs y descarga de archivos
from django.views.decorators.csrf import csrf_exempt  # Exime validación CSRF en endpoints llamados por fetch/JS
from django.views.decorators.http import require_POST  # Restringe endpoints a peticiones POST

# SDK oficial de Google Gemini
from google import genai
from google.genai import types

# Modelos propios de la aplicación tienda
from .models import Producto, Pedido, Categoria, Promocion, ConfiguracionLocal


# ==============================================================================
# 1. FUNCIONES AUXILIARES DE CORREO TRANSACCIONAL (BREVO SMTP)
# ==============================================================================

def enviar_comprobante_correo(pedido):
    """
    Envía un correo automático al cliente apenas su pago es aprobado por Mercado Pago.
    Incluye el número de orden diario (#AAMMDD-001), tiempo estimado y detalle de productos.
    """
    if not pedido.correo_cliente:
        return  # Si el cliente no ingresó correo, no intenta enviar nada

    try:
        items_texto = "\n".join(
            [f"  • {item['cantidad']}x {item['nombre']} (${int(item['precio']) * int(item['cantidad']):,})" for item in pedido.get_productos()]
        )
        nota_texto = f"\nNotas para cocina: {pedido.comentarios}" if pedido.comentarios else ""
        
        cuerpo = (
            f"¡Gracias por tu pedido en El Sanguchón 2.0!\n\n"
            f"====================================\n"
            f"TU NÚMERO DE ORDEN: #{pedido.numero_orden}\n"
            f"N° DE CLIENTE DEL DÍA: #{pedido.numero_cliente}\n"
            f"Tiempo estimado de retiro: {pedido.tiempo_estimado} minutos\n"
            f"====================================\n\n"
            f"Detalle de tu pedido:\n"
            f"{items_texto}\n"
            f"{nota_texto}\n\n"
            f"Total pagado: ${pedido.total:,}\n\n"
            f"Presenta este número de orden al retirar en el local. ¡Te esperamos!"
        )

        send_mail(
            subject=f"🍔 Comprobante Orden #{pedido.numero_orden} - El Sanguchón 2.0",
            message=cuerpo,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@elsanguchon.cl'),
            recipient_list=[pedido.correo_cliente],
            fail_silently=True,
        )
    except Exception as e:
        print(f"Error enviando correo del pedido #{pedido.numero_orden}: {e}")


def enviar_correo_pedido_listo(pedido):
    """
    Envía un segundo correo automático cuando cocina presiona el botón 'LISTO / ENTREGADO'
    en el panel KDS, avisando al cliente que ya puede retirar en el mesón.
    """
    if not pedido.correo_cliente:
        return

    try:
        items_texto = "\n".join(
            [f"  • {item['cantidad']}x {item['nombre']}" for item in pedido.get_productos()]
        )
        cuerpo = (
            f"¡Hola! Tu pedido en El Sanguchón 2.0 ya está LISTO PARA RETIRAR.\n\n"
            f"====================================\n"
            f"NÚMERO DE ORDEN: #{pedido.numero_orden}\n"
            f"N° DE CLIENTE DEL DÍA: #{pedido.numero_cliente}\n"
            f"====================================\n\n"
            f"Resumen de tu pedido:\n"
            f"{items_texto}\n\n"
            f"Acércate al mesón de entrega e indica tu número de orden. ¡Buen provecho!"
        )

        send_mail(
            subject=f"✅ ¡Tu Pedido #{pedido.numero_orden} está LISTO! - El Sanguchón",
            message=cuerpo,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'sanguchon8@gmail.com'),
            recipient_list=[pedido.correo_cliente],
            fail_silently=True,
        )
    except Exception as e:
        print(f"Error enviando correo de pedido listo #{pedido.numero_orden}: {e}")


# ==============================================================================
# 2. VISTA PRINCIPAL DE LA TIENDA (CATÁLOGO PÚBLICO)
# ==============================================================================

def index(request):
    """
    Carga la página principal de la tienda con:
    - Promociones activas.
    - Categorías ordenadas junto con sus productos disponibles.
    - Estado operativo actual del local (abierto, pausado, cerrado, demora estimada).
    """
    promociones = Promocion.objects.filter(disponible=True)
    categorias = Categoria.objects.prefetch_related('productos').order_by('orden', 'id')
    config = ConfiguracionLocal.obtener()
    estado_local = config.calcular_estado_operativo()
    
    return render(request, 'tienda/index.html', {
        'promociones': promociones,
        'categorias': categorias,
        'estado_local': estado_local,
    })


# ==============================================================================
# 3. SISTEMA DE USUARIOS, REGISTRO, INICIO DE SESIÓN Y GESTIÓN DE ROLES
# ==============================================================================

def registro_usuario(request):
    """
    Permite que cualquier visitante cree una cuenta de Cliente normal (is_staff=False)
    en la base de datos usando su nombre, correo y contraseña. Inicia sesión automáticamente.
    """
    if request.user.is_authenticated:
        return redirect('index')

    error = None
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        correo = request.POST.get('correo', '').strip().lower()
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')

        if not nombre or not correo or not password:
            error = "Por favor completa todos los campos."
        elif password != password2:
            error = "Las contraseñas no coinciden."
        elif len(password) < 6:
            error = "La contraseña debe tener al menos 6 caracteres."
        elif User.objects.filter(username=correo).exists() or User.objects.filter(email=correo).exists():
            error = "Ya existe una cuenta registrada con ese correo electrónico."
        else:
            nuevo_usuario = User.objects.create_user(
                username=correo,
                email=correo,
                password=password,
                first_name=nombre
            )
            login(request, nuevo_usuario)
            return redirect('index')

    return render(request, 'tienda/registro.html', {'error': error})


def login_usuario(request):
    """
    Inicia sesión validando correo o nombre de usuario.
    - Si es Administrador (is_staff=True), lo redirige directo a Cocina (/panel-pedidos/).
    - Si es Cliente normal (is_staff=False), lo redirige a la tienda (/).
    """
    if request.user.is_authenticated:
        return redirect('index')

    error = None
    if request.method == 'POST':
        identificador = request.POST.get('correo', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=identificador, password=password)
        if not user:
            user_obj = User.objects.filter(email__iexact=identificador).first()
            if user_obj:
                user = authenticate(request, username=user_obj.username, password=password)

        if user is not None:
            if user.is_active:
                login(request, user)
                next_url = request.GET.get('next')
                if next_url:
                    return redirect(next_url)
                return redirect('panel_admin_pedidos' if user.is_staff else 'index')
            else:
                error = "Esta cuenta se encuentra desactivada. Contacta al local."
        else:
            error = "Correo/usuario o contraseña incorrectos."

    return render(request, 'tienda/login.html', {'error': error})


def logout_usuario(request):
    """Cierra la sesión activa del usuario y vuelve al inicio de la tienda."""
    logout(request)
    return redirect('index')


@staff_member_required(login_url='login_usuario')
def gestion_usuarios(request):
    """
    Vista exclusiva para Administradores: muestra la tabla de todos los usuarios
    registrados (Clientes y Admins) para gestionar sus roles y accesos.
    """
    usuarios = User.objects.all().order_by('-date_joined')
    return render(request, 'tienda/gestion_usuarios.html', {
        'usuarios': usuarios,
        'total_usuarios': usuarios.count(),
        'total_admins': usuarios.filter(is_staff=True).count(),
    })


@staff_member_required(login_url='login_usuario')
def toggle_admin_usuario(request, user_id):
    """
    Alterna el rol de un usuario entre Cliente normal (is_staff=False)
    y Administrador (is_staff=True). Protege al usuario actual para no auto-quitarse permisos.
    """
    if request.method == 'POST':
        usuario_obj = get_object_or_404(User, id=user_id)
        if usuario_obj.id != request.user.id:
            usuario_obj.is_staff = not usuario_obj.is_staff
            usuario_obj.save()
    return redirect('gestion_usuarios')


@staff_member_required(login_url='login_usuario')
def toggle_activo_usuario(request, user_id):
    """
    Activa o bloquea el acceso de una cuenta de usuario sin eliminar su historial.
    """
    if request.method == 'POST':
        usuario_obj = get_object_or_404(User, id=user_id)
        if usuario_obj.id != request.user.id:
            usuario_obj.is_active = not usuario_obj.is_active
            usuario_obj.save()
    return redirect('gestion_usuarios')


# ==============================================================================
# 4. ADMINISTRACIÓN DE MENÚ, CATEGORÍAS Y PROMOCIONES (SOLO ADMINS / STAFF)
# ==============================================================================

@staff_member_required(login_url='login_usuario')
def admin_panel(request):
    """
    Panel de gestión de carta: permite crear nuevos productos y listar
    todos los productos, categorías y promociones existentes.
    """
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        descripcion = request.POST.get('descripcion')
        precio = request.POST.get('precio')
        categoria_id = request.POST.get('categoria')
        imagen = request.FILES.get('imagen')

        categoria = Categoria.objects.filter(id=categoria_id).first() if categoria_id else None

        Producto.objects.create(
            categoria=categoria,
            nombre=nombre,
            descripcion=descripcion,
            precio=precio,
            imagen=imagen
        )
        return redirect('admin_panel')

    productos = Producto.objects.all()
    categorias = Categoria.objects.all()
    promociones = Promocion.objects.all()
    return render(request, 'tienda/admin.html', {
        'productos': productos,
        'categorias': categorias,
        'promociones': promociones,
    })


@staff_member_required(login_url='login_usuario')
def crear_categoria(request):
    """Crea una nueva sección/categoría en la carta con un número de orden."""
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        orden = request.POST.get('orden') or 1
        if nombre:
            Categoria.objects.create(nombre=nombre, orden=orden)
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def crear_promocion(request):
    """Crea una nueva promoción o combo y guarda las cantidades elegidas por producto."""
    if request.method == 'POST':
        nombre = (request.POST.get('nombre') or '').strip()
        descripcion_extra = (request.POST.get('descripcion') or '').strip()
        precio = request.POST.get('precio')
        imagen = request.FILES.get('imagen')
        productos_ids = request.POST.getlist('productos_ids')

        detalles_cantidades = []
        for pid in productos_ids:
            prod_obj = Producto.objects.filter(id=pid).first()
            if prod_obj:
                cant_raw = request.POST.get(f'cantidad_{pid}', '1')
                try:
                    cant = max(1, int(cant_raw))
                except (ValueError, TypeError):
                    cant = 1
                detalles_cantidades.append(f"{cant}x {prod_obj.nombre}")

        resumen_items = ", ".join(detalles_cantidades)
        if resumen_items and descripcion_extra:
            descripcion_final = f"Incluye: {resumen_items}. {descripcion_extra}"
        elif resumen_items:
            descripcion_final = f"Incluye: {resumen_items}"
        else:
            descripcion_final = descripcion_extra

        promo = Promocion.objects.create(
            nombre=nombre,
            descripcion=descripcion_final,
            precio=precio,
            imagen=imagen,
            disponible=True
        )
        if productos_ids:
            promo.productos.set(productos_ids)
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def toggle_promocion(request, id):
    """Activa o pausa la visibilidad de una promoción en la tienda."""
    promo = get_object_or_404(Promocion, id=id)
    promo.disponible = not promo.disponible
    promo.save()
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def eliminar_promocion(request, id):
    """Elimina permanentemente una promoción."""
    promo = get_object_or_404(Promocion, id=id)
    promo.delete()
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def eliminar_producto(request, id):
    """Elimina permanentemente un producto de la carta."""
    producto = get_object_or_404(Producto, id=id)
    producto.delete()
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def toggle_producto(request, id):
    """Marca un producto como disponible o agotado sin borrarlo."""
    producto = get_object_or_404(Producto, id=id)
    producto.disponible = not producto.disponible
    producto.save()
    return redirect('admin_panel')


@staff_member_required(login_url='login_usuario')
def editar_producto(request, id):
    """Actualiza nombre, precio, descripción, categoría o foto de un producto existente."""
    producto = get_object_or_404(Producto, id=id)
    if request.method == 'POST':
        producto.nombre = request.POST.get('nombre')
        producto.precio = request.POST.get('precio')
        producto.descripcion = request.POST.get('descripcion')
        
        categoria_id = request.POST.get('categoria')
        if categoria_id:
            producto.categoria = Categoria.objects.filter(id=categoria_id).first()
        
        if request.FILES.get('imagen'):
            producto.imagen = request.FILES.get('imagen')
            
        producto.save()
        return redirect('admin_panel')


# ==============================================================================
# 5. PASARELA DE PAGO (INTEGRACIÓN MERCADO PAGO)
# ==============================================================================

@csrf_exempt
def procesar_pago(request):
    """
    Recibe el carrito desde JavaScript, verifica que el local esté abierto,
    crea el Pedido en estado 'pendiente_pago' y genera el link de pago de Mercado Pago.
    """
    if request.method == 'POST':
        config = ConfiguracionLocal.obtener()
        estado_local = config.calcular_estado_operativo()
        if not estado_local['puede_pedir']:
            return JsonResponse({'error': 'La toma de pedidos está pausada o el local se encuentra cerrado.'}, status=403)

        sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)
        body = json.loads(request.body)
        carrito_frontend = body.get('carrito', [])
        comentarios = body.get('comentarios', '').strip()
        correo_cliente = body.get('correo_cliente', '').strip()
        
        total_pedido = sum(int(item['precio']) * int(item['cantidad']) for item in carrito_frontend)
        
        pedido_temp = Pedido.objects.create(
            payment_id="TEMP",
            productos_json=json.dumps(carrito_frontend),
            total=total_pedido,
            estado='pendiente_pago',
            comentarios=comentarios,
            correo_cliente=correo_cliente,
            tiempo_estimado=estado_local['tiempo_estimado']
        )
        ref_externa = f"ORDEN-{pedido_temp.id}"
        pedido_temp.payment_id = ref_externa
        pedido_temp.save()

        items_mercadopago = []
        for producto in carrito_frontend:
            items_mercadopago.append({
                "title": producto['nombre'],
                "quantity": int(producto['cantidad']),
                "unit_price": float(producto['precio']),
                "currency_id": "CLP"
            })

        preference_data = {
            "items": items_mercadopago,
            "external_reference": ref_externa,
            "back_urls": {
                "success": "http://localhost:8000/exito/",
                "failure": "http://localhost:8000/fallo/",
                "pending": "http://localhost:8000/pendiente/"
            },
        }

        preference_response = sdk.preference().create(preference_data)
        if preference_response.get("status") == 201:
            return JsonResponse({'link_de_pago': preference_response["response"]["init_point"]})
            
        return JsonResponse({'error': 'Mercado Pago rechazó el pago'}, status=400)


# ==============================================================================
# 6. VISTAS DE RETORNO DE PAGO (ÉXITO, FALLO, PENDIENTE)
# ==============================================================================

@csrf_exempt
def pago_exitoso(request):
    """
    Pantalla a la que vuelve el cliente tras pagar. Si el pago fue aprobado,
    confirma el pedido en cocina ('aceptado') y dispara el correo comprobante.
    """
    payment_id = request.GET.get('payment_id')
    status = request.GET.get('status')
    external_ref = request.GET.get('external_reference')
    pedido_actual = None

    if payment_id and status == 'approved':
        pedido_actual = Pedido.objects.filter(payment_id=str(payment_id)).first()
        if not pedido_actual and external_ref:
            pedido_actual = Pedido.objects.filter(payment_id=external_ref).first()
            if pedido_actual:
                pedido_actual.payment_id = str(payment_id)
                pedido_actual.estado = 'aceptado'
                pedido_actual.save()
                enviar_comprobante_correo(pedido_actual)

    return render(request, 'pago/exito.html', {
        'payment_id': payment_id,
        'status': status,
        'pedido': pedido_actual
    })


def pago_fallido(request):
    """Pantalla mostrada si el pago es rechazado o cancelado."""
    return render(request, 'pago/fallo.html')


def pago_pendiente(request):
    """Pantalla mostrada si el medio de pago queda pendiente de acreditación."""
    return render(request, 'pendiente.html')


# ==============================================================================
# 7. PANEL KDS DE COCINA EN VIVO Y REPORTE DE VENTAS / CIERRE DE CAJA
# ==============================================================================

@staff_member_required(login_url='login_usuario')
def panel_admin_pedidos(request):
    """Renderiza el monitor KDS de cocina en tiempo real."""
    return render(request, 'tienda/panel_admin.html')


@staff_member_required(login_url='login_usuario')
def reporte_ventas(request):
    """
    Calcula y muestra el reporte de ventas y cierre de caja por rango de fechas.
    """
    hoy = timezone.localtime().date()
    fecha_inicio_str = request.GET.get('desde', hoy.strftime('%Y-%m-%d'))
    fecha_fin_str = request.GET.get('hasta', hoy.strftime('%Y-%m-%d'))

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_str, '%Y-%m-%d').date()
    except ValueError:
        fecha_inicio = hoy
        fecha_inicio_str = hoy.strftime('%Y-%m-%d')

    try:
        fecha_fin = datetime.strptime(fecha_fin_str, '%Y-%m-%d').date()
    except ValueError:
        fecha_fin = hoy
        fecha_fin_str = hoy.strftime('%Y-%m-%d')

    tz = timezone.get_current_timezone()
    inicio_dt = timezone.make_aware(datetime.combine(fecha_inicio, time.min), tz)
    fin_dt = timezone.make_aware(datetime.combine(fecha_fin, time.max), tz)

    pedidos_pagados = Pedido.objects.filter(
        fecha_creacion__range=(inicio_dt, fin_dt)
    ).exclude(estado='pendiente_pago').order_by('-fecha_creacion')

    total_recaudado = 0
    cantidad_pedidos = pedidos_pagados.count()
    pedidos_completados = 0
    pedidos_en_curso = 0
    productos_conteo = {}
    lista_pedidos = []

    for p in pedidos_pagados:
        total_recaudado += p.total
        if p.estado in ['listo', 'completado']:
            pedidos_completados += 1
        else:
            pedidos_en_curso += 1

        items = p.get_productos()
        for item in items:
            nombre = item.get('nombre', 'Producto')
            cant = int(item.get('cantidad', 1))
            subtotal = int(item.get('precio', 0)) * cant

            if nombre not in productos_conteo:
                productos_conteo[nombre] = {'nombre': nombre, 'cantidad': 0, 'ingresos': 0}
            productos_conteo[nombre]['cantidad'] += cant
            productos_conteo[nombre]['ingresos'] += subtotal

        fecha_local = timezone.localtime(p.fecha_creacion)
        lista_pedidos.append({
            'numero_orden': p.numero_orden or f"#{p.id}",
            'numero_cliente': p.numero_cliente,
            'fecha': fecha_local.strftime('%d/%m/%Y'),
            'hora': fecha_local.strftime('%H:%M'),
            'correo': p.correo_cliente or 'Sin correo',
            'estado': p.get_estado_display(),
            'estado_raw': p.estado,
            'items': items,
            'total': f"{p.total:,}".replace(',', '.'),
        })

    ticket_promedio_num = int(total_recaudado / cantidad_pedidos) if cantidad_pedidos > 0 else 0
    ranking_productos = sorted(
        productos_conteo.values(),
        key=lambda x: (x['cantidad'], x['ingresos']),
        reverse=True
    )
    for prod in ranking_productos:
        prod['ingresos'] = f"{prod['ingresos']:,}".replace(',', '.')

    return render(request, 'tienda/reporte_ventas.html', {
        'fecha_inicio': fecha_inicio_str,
        'fecha_fin': fecha_fin_str,
        'total_recaudado': f"{total_recaudado:,}".replace(',', '.'),
        'cantidad_pedidos': cantidad_pedidos,
        'pedidos_completados': pedidos_completados,
        'pedidos_en_curso': pedidos_en_curso,
        'ticket_promedio': f"{ticket_promedio_num:,}".replace(',', '.'),
        'ranking_productos': ranking_productos,
        'pedidos': lista_pedidos,
    })
    

@staff_member_required(login_url='login_usuario')
def exportar_reporte_excel(request):
    """
    Genera y descarga un archivo CSV (UTF-8 con BOM y separador punto y coma)
    optimizado para abrirse directamente en Excel con Fecha y Hora separadas.
    """
    hoy = timezone.localtime().date()
    fecha_inicio_str = request.GET.get('desde', hoy.strftime('%Y-%m-%d'))
    fecha_fin_str = request.GET.get('hasta', hoy.strftime('%Y-%m-%d'))

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_str, '%Y-%m-%d').date()
    except ValueError:
        fecha_inicio = hoy
        fecha_inicio_str = hoy.strftime('%Y-%m-%d')

    try:
        fecha_fin = datetime.strptime(fecha_fin_str, '%Y-%m-%d').date()
    except ValueError:
        fecha_fin = hoy
        fecha_fin_str = hoy.strftime('%Y-%m-%d')

    tz = timezone.get_current_timezone()
    inicio_dt = timezone.make_aware(datetime.combine(fecha_inicio, time.min), tz)
    fin_dt = timezone.make_aware(datetime.combine(fecha_fin, time.max), tz)

    pedidos_pagados = Pedido.objects.filter(
        fecha_creacion__range=(inicio_dt, fin_dt)
    ).exclude(estado='pendiente_pago').order_by('fecha_creacion')

    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    nombre_archivo = f"Cierre_Ventas_{fecha_inicio_str}_al_{fecha_fin_str}.csv"
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'

    writer = csv.writer(response, delimiter=';')
    writer.writerow(['REPORTE DE VENTAS - EL SANGUCHÓN 2.0'])
    writer.writerow(['Período:', f'{fecha_inicio_str} al {fecha_fin_str}'])
    writer.writerow([])
    writer.writerow(['N° Orden', 'Cliente Día', 'Fecha', 'Hora', 'Correo Cliente', 'Detalle Productos', 'Comentarios', 'Estado', 'Total ($)'])

    total_recaudado = 0
    for p in pedidos_pagados:
        total_recaudado += p.total
        fecha_local = timezone.localtime(p.fecha_creacion)
        items_str = " | ".join([f"{i.get('cantidad', 1)}x {i.get('nombre', '')}" for i in p.get_productos()])
        writer.writerow([
            p.numero_orden or f"#{p.id}",
            p.numero_cliente or '',
            fecha_local.strftime('%d-%m-%Y'),
            fecha_local.strftime('%H:%M'),
            p.correo_cliente or 'Sin correo',
            items_str,
            p.comentarios or '',
            p.get_estado_display(),
            p.total
        ])

    writer.writerow([])
    writer.writerow(['', '', '', '', '', '', '', 'TOTAL ÓRDENES:', pedidos_pagados.count()])
    writer.writerow(['', '', '', '', '', '', '', 'TOTAL RECAUDADO ($):', total_recaudado])

    return response


@staff_member_required(login_url='login_usuario')
def api_obtener_pedidos(request):
    """
    Endpoint consultado periódicamente por el KDS de cocina.
    """
    sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)
    
    pendientes = Pedido.objects.filter(estado='pendiente_pago')
    for p in pendientes:
        if p.payment_id.startswith("ORDEN-"):
            busqueda = sdk.payment().search({"external_reference": p.payment_id, "status": "approved"})
            resultados = busqueda.get("response", {}).get("results", [])
            if resultados:
                pago_real = resultados[0]
                p.payment_id = str(pago_real["id"])
                p.estado = 'aceptado'
                p.save()
                enviar_comprobante_correo(p)

    pedidos = Pedido.objects.filter(estado__in=['nuevo', 'aceptado']).order_by('fecha_creacion')
    data = []
    for p in pedidos:
        data.append({
            'id': p.id,
            'numero_orden': p.numero_orden,
            'numero_cliente': p.numero_cliente,
            'payment_id': p.payment_id,
            'productos': p.get_productos(),
            'total': p.total,
            'estado': p.estado,
            'hora': timezone.localtime(p.fecha_creacion).strftime('%H:%M'),
            'timestamp_creacion': int(p.fecha_creacion.timestamp() * 1000),
            'comentarios': p.comentarios or '',
            'tiempo_estimado': p.tiempo_estimado,
        })

    config = ConfiguracionLocal.obtener()
    return JsonResponse({
        'pedidos': data,
        'estado_local': config.calcular_estado_operativo()
    })


@csrf_exempt
@staff_member_required(login_url='login_usuario')
def cambiar_estado_pedido(request, pedido_id):
    """
    Cambia el estado de un pedido desde el panel de cocina y envía correo al cliente.
    """
    if request.method == 'POST':
        pedido = get_object_or_404(Pedido, id=pedido_id)
        estado_anterior = pedido.estado
        body = json.loads(request.body)
        nuevo_estado = body.get('estado') or body.get('nuevo_estado') or 'completado'
        pedido.estado = nuevo_estado
        pedido.save()

        if nuevo_estado in ['listo', 'completado'] and estado_anterior not in ['listo', 'completado']:
            enviar_correo_pedido_listo(pedido)

        return JsonResponse({'status': 'ok', 'estado': pedido.estado})
    return JsonResponse({'error': 'Método no permitido'}, status=405)


@csrf_exempt
@staff_member_required(login_url='login_usuario')
def api_configuracion_local(request):
    """
    Permite abrir, pausar por minutos o cerrar el local desde cocina.
    """
    config = ConfiguracionLocal.obtener()
    if request.method == 'POST':
        body = json.loads(request.body)
        if 'estado_manual' in body:
            nuevo_estado = body['estado_manual']
            config.estado_manual = nuevo_estado
            
            if nuevo_estado == 'abierto':
                config.pausado_hasta = None
                config.usar_horario = False
            elif nuevo_estado == 'pausado':
                mins = body.get('minutos_pausa')
                if mins and int(mins) > 0:
                    config.pausado_hasta = timezone.now() + timedelta(minutes=int(mins))
                else:
                    config.pausado_hasta = None
            else:
                config.pausado_hasta = None

        if 'usar_horario' in body:
            config.usar_horario = bool(body['usar_horario'])
        if 'hora_apertura' in body and body['hora_apertura']:
            h, m = map(int, body['hora_apertura'].split(':'))
            config.hora_apertura = time(h, m)
        if 'hora_cierre' in body and body['hora_cierre']:
            h, m = map(int, body['hora_cierre'].split(':'))
            config.hora_cierre = time(h, m)
        if 'tiempo_base_minutos' in body:
            config.tiempo_base_minutos = int(body['tiempo_base_minutos'])
        if 'minutos_extra_lote' in body:
            config.minutos_extra_lote = int(body['minutos_extra_lote'])
        if 'pedidos_por_lote' in body:
            config.pedidos_por_lote = int(body['pedidos_por_lote'])
        if 'max_pedidos_activos' in body:
            config.max_pedidos_activos = int(body['max_pedidos_activos'])
        config.save()
    return JsonResponse(config.calcular_estado_operativo())


# ==============================================================================
# 8. API CHATBOT GARZÓN VIRTUAL CON GEMINI (CASCADA GRATUITA ANTI-CONGESTIÓN)
# ==============================================================================

@csrf_exempt
@require_POST
def chatbot_api(request):
    """
    Garzón Virtual con Gemini (cascada gratuita), blindado a temática gastronómica,
    optimizado en consumo de tokens y con respaldo por búsqueda de texto en BD
    si la API externa falla o no hay conexión.
    """
    try:
        data = json.loads(request.body)
        mensaje_usuario = (data.get("mensaje") or "").strip()
        historial = data.get("historial") or []

        if not mensaje_usuario:
            return JsonResponse({
                "respuesta": "¡Hola! Escríbeme qué te gustaría pedir o consultar de nuestra carta.",
                "acciones_carrito": []
            })

        # Ahorro de tokens: evita gastar IA en textos excesivamente largos
        if len(mensaje_usuario) > 250:
            return JsonResponse({
                "respuesta": "¡Escríbeme cortito qué sándwich, promo o bebida buscas y te ayudo al tiro!",
                "acciones_carrito": []
            })

        productos = list(Producto.objects.filter(disponible=True).select_related("categoria"))
        promos = list(Promocion.objects.filter(disponible=True).prefetch_related("productos"))

        # Catálogo compacto para gastar pocos tokens de entrada
        catalogo_lineas = ["PRODUCTOS:"]
        for p in productos:
            catalogo_lineas.append(f"- id:{p.id} | {p.nombre} | ${p.precio}")

        catalogo_lineas.append("\nPROMOS:")
        for pr in promos:
            catalogo_lineas.append(f"- id:promo-{pr.id} | {pr.nombre} | ${pr.precio}")

        catalogo_texto = "\n".join(catalogo_lineas)

        system_instruction = f"""
Eres el Garzón Virtual de 'El Sanguchón 2.0'. Solo atiendes consultas, recomendaciones y pedidos de comida y bebidas de este local.

REGLAS ESTRICTAS:
1. TEMA ESTRICTO: Si el usuario pregunta algo que NO sea de comida, bebidas, promociones, precios o pedidos de El Sanguchón 2.0 (ej: matemáticas, tareas, historia, programación, chistes o temas generales), NO respondas la pregunta: recházala amablemente en 1-2 líneas, redirige a la carta y deja `acciones_carrito` en `[]`.
2. SOLO usa productos o promos del CATÁLOGO de abajo. Nunca inventes platos ni precios.
3. Si pide agregar al carrito (ej: "quiero 2 completos italianos", "ponme una promo"), agrégalo en `acciones_carrito` con su `id` exacto, `nombre`, `precio` entero y `cantidad` entera. Si solo consulta o saluda, deja `acciones_carrito` en `[]`.
4. Máximo 3 líneas, tono chileno amable y directo.
5. SIN Markdown: no uses **, *, # ni guiones bajos. Solo texto plano y emojis.

CATÁLOGO:
{catalogo_texto}
"""

        api_key = getattr(settings, "GEMINI_API_KEY", None) or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY no configurada")

        client = genai.Client(api_key=api_key)

        contenido_chat = []
        for turno in historial[-4:]:
            rol = "user" if turno.get("rol") == "user" else "model"
            texto_turno = (turno.get("texto") or "")[:300]
            if texto_turno:
                contenido_chat.append(
                    types.Content(role=rol, parts=[types.Part.from_text(text=texto_turno)])
                )
        contenido_chat.append(
            types.Content(role="user", parts=[types.Part.from_text(text=mensaje_usuario)])
        )

        response_schema = types.Schema(
            type=types.Type.OBJECT,
            properties={
                "respuesta": types.Schema(type=types.Type.STRING),
                "acciones_carrito": types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "id": types.Schema(type=types.Type.STRING),
                            "nombre": types.Schema(type=types.Type.STRING),
                            "precio": types.Schema(type=types.Type.INTEGER),
                            "cantidad": types.Schema(type=types.Type.INTEGER),
                        },
                        required=["id", "nombre", "precio", "cantidad"],
                    ),
                ),
            },
            required=["respuesta", "acciones_carrito"],
        )

        modelos_disponibles = [
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            "gemini-2.5-flash",
        ]

        response = None
        ultimo_error = None

        for modelo in modelos_disponibles:
            try:
                response = client.models.generate_content(
                    model=modelo,
                    contents=contenido_chat,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=0.3,
                        max_output_tokens=180,
                    ),
                )
                break
            except Exception as err_modelo:
                ultimo_error = err_modelo
                continue

        if response is None:
            raise ultimo_error

        resultado = json.loads(response.text)
        respuesta_limpia = (resultado.get("respuesta") or "").replace("**", "").replace("*", "").strip()

        # Validación de seguridad: solo permitir IDs reales del catálogo
        ids_productos = {str(p.id): p for p in productos}
        ids_promos = {f"promo-{pr.id}": pr for pr in promos}
        acciones_validadas = []

        for item in (resultado.get("acciones_carrito") or []):
            item_id = str(item.get("id", "")).strip()
            cant = max(1, min(int(item.get("cantidad") or 1), 20))
            if item_id in ids_productos:
                prod_real = ids_productos[item_id]
                acciones_validadas.append({
                    "id": str(prod_real.id),
                    "nombre": prod_real.nombre,
                    "precio": int(prod_real.precio),
                    "cantidad": cant,
                })
            elif item_id in ids_promos:
                promo_real = ids_promos[item_id]
                acciones_validadas.append({
                    "id": item_id,
                    "nombre": promo_real.nombre,
                    "precio": int(promo_real.precio),
                    "cantidad": cant,
                })

        return JsonResponse({
            "respuesta": respuesta_limpia or "¡Hola! ¿Qué te gustaría pedir hoy?",
            "acciones_carrito": acciones_validadas,
        })

    except Exception as e:
        print(f"Fallback por texto activado en chatbot_api: {e}")

        # Respaldo local por búsqueda de texto en la BD (0 tokens, funciona sin IA/internet)
        msg = (data.get("mensaje") or "").lower() if "data" in locals() else ""
        productos_fallback = Producto.objects.filter(disponible=True) if "productos" not in locals() else productos
        promos_fallback = Promocion.objects.filter(disponible=True) if "promos" not in locals() else promos

        coincidencias_prod = [
            p for p in productos_fallback
            if p.nombre.lower() in msg or any(w in p.nombre.lower() for w in msg.split() if len(w) > 3)
        ]
        coincidencias_promo = [
            pr for pr in promos_fallback
            if pr.nombre.lower() in msg or any(w in pr.nombre.lower() for w in msg.split() if len(w) > 3)
        ]

        if coincidencias_prod or coincidencias_promo:
            lineas = ["Encontré estas opciones en nuestra carta (modo rápido):"]
            for p in coincidencias_prod[:4]:
                lineas.append(f"• {p.nombre} - ${p.precio}")
            for pr in coincidencias_promo[:3]:
                lineas.append(f"• Promo {pr.nombre} - ${pr.precio}")
            lineas.append("Puedes sumarlas directo con el botón de la carta o indicarme cuál quieres.")
            return JsonResponse({"respuesta": "\n".join(lineas), "acciones_carrito": []}, status=200)

        return JsonResponse({
            "respuesta": "¡Hola! Estoy en modo rápido en la plancha 🍔. Pregúntame por algún sándwich, promo o bebida de la carta.",
            "acciones_carrito": []
        }, status=200)


# ==============================================================================
# RESPALDO COMENTADO: VERSIÓN ANTERIOR DEL CHATBOT POR REGLAS FIJAS (SIN IA)
# ==============================================================================
# @csrf_exempt
# def chatbot_api_reglas_antiguo(request):
#     """
#     Procesa los mensajes del chat flotante de la tienda, busca coincidencias en la carta
#     y permite agregar productos confirmados directamente al carrito del cliente.
#     """
#     if request.method == 'POST':
#         try:
#             data = json.loads(request.body)
#             mensaje_raw = data.get('mensaje', '').strip()
#             mensaje = mensaje_raw.lower()
#
#             if not mensaje:
#                 return JsonResponse({'respuesta': 'Estimado cliente, por favor escriba su consulta o pedido.'})
#
#             pedido_pendiente = request.session.get('pedido_pendiente', None)
#
#             productos_db = list(Producto.objects.all())
#             acciones_carrito = []
#             respuesta_texto = ""
#
#             afirmativas = ["si", "sí", "sii", "confirma", "confirmar", "dale", "de acuerdo", "por favor", "claro", "porfa", "agregalo", "agregar"]
#             negativas = ["no", "nop", "noo", "cancela", "cancelar", "cambiar", "otra cosa"]
#
#             if pedido_pendiente:
#                 if any(word in mensaje for word in afirmativas):
#                     acciones_carrito.append(pedido_pendiente)
#                     respuesta_texto = f"¡Marchando! He agregado **'{pedido_pendiente['nombre']}'** (${pedido_pendiente['precio']}) a su carrito.\n\n¿Desea agregar alguna bebida, papas fritas o algo más a su orden?"
#                     request.session['pedido_pendiente'] = None
#                     return JsonResponse({'respuesta': respuesta_texto, 'acciones_carrito': acciones_carrito})
#
#                 elif any(word in mensaje for word in negativas):
#                     request.session['pedido_pendiente'] = None
#                     respuesta_texto = "Entendido, no he agregado ese producto a la orden. ¿Qué otra opción le gustaría revisar o pedir de nuestra carta?"
#                     return JsonResponse({'respuesta': respuesta_texto, 'acciones_carrito': []})
#
#             categorias_keywords = {
#                 'hamburguesa': ['hamburguesa', 'burger', 'burguer'],
#                 'as_completo': ['as', 'completo', 'vienesa'],
#                 'fajita': ['fajita', 'wrap'],
#                 'papas': ['papas', 'papita', 'fries', 'chorrillana'],
#                 'promo': ['2x1', 'promo', 'churrasco', 'lomito', 'mechada'],
#                 'bebida': ['bebida', 'coca', 'sprite', 'fanta', 'jugo', 'agua']
#             }
#
#             categoria_detectada = None
#             for cat, keywords in categorias_keywords.items():
#                 if any(kw in mensaje for kw in keywords):
#                     categoria_detectada = cat
#                     break
#
#             prod_especifico = None
#             for p in productos_db:
#                 p_nombre = p.nombre.lower()
#                 palabras_p = [w for w in p_nombre.split() if len(w) > 2 and w not in ["con", "para", "los", "las", "del"]]
#                 
#                 if p_nombre in mensaje or (len(palabras_p) >= 2 and all(w in mensaje for w in palabras_p)):
#                     prod_especifico = p
#                     break
#
#             if prod_especifico:
#                 request.session['pedido_pendiente'] = {
#                     'id': prod_especifico.id,
#                     'nombre': prod_especifico.nombre,
#                     'precio': prod_especifico.precio,
#                     'cantidad': 1
#                 }
#                 respuesta_texto = f"Excelente elección. El producto **'{prod_especifico.nombre}'** tiene un valor de **${prod_especifico.precio}**.\n\n¿Está seguro de que desea agregarlo a su carrito de compras?"
#
#             elif categoria_detectada:
#                 keywords_cat = categorias_keywords[categoria_detectada]
#                 coincidencias = [p for p in productos_db if any(kw in p.nombre.lower() or kw in p.descripcion.lower() for kw in keywords_cat)]
#
#                 if coincidencias:
#                     lista_ops = "\n".join([f"- **{c.nombre}** (${c.precio}): {c.descripcion}" for c in coincidencias])
#                     respuesta_texto = f"Nuestras opciones disponibles en esta categoría son:\n\n{lista_ops}\n\n¿Cuál de ellas le gustaría ordenar?"
#                 else:
#                     respuesta_texto = "Actualmente no contamos con productos registrados para esa categoría. ¿Le gustaría revisar nuestros Sándwiches 2x1, Hamburguesas o As XL?"
#
#             else:
#                 respuesta_texto = "¡Hola! Le saluda el Garzón Virtual de El Sanguchón 2.0 🍔.\n\n¿En qué le puedo servir hoy? Le puedo ofrecer:\n- 🍔 **Hamburguesas Caseras**\n- 🌯 **Fajitas y Wraps**\n- 🌭 **As y Vienesas** (XL / Jumbo)\n- 🍟 **Papas Fritas y Chorrillanas**\n- 🥤 **Bebidas y Refrescos**\n- 🥪 **Promociones 2x1**\n\n¿Qué categoría desea consultar?"
#
#             return JsonResponse({
#                 'respuesta': respuesta_texto,
#                 'acciones_carrito': acciones_carrito
#             })
#
#         except Exception as e:
#             return JsonResponse({'respuesta': 'Inconveniente interno al procesar la solicitud.', 'error': str(e)}, status=400)
#
#     return JsonResponse({'error': 'Método no permitido'}, status=405)