from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),

    # Autenticación y Usuarios
    path('registro/', views.registro_usuario, name='registro_usuario'),
    path('login/', views.login_usuario, name='login_usuario'),
    path('logout/', views.logout_usuario, name='logout_usuario'),
    path('gestion-usuarios/', views.gestion_usuarios, name='gestion_usuarios'),
    path('gestion-usuarios/toggle-admin/<int:user_id>/', views.toggle_admin_usuario, name='toggle_admin_usuario'),
    path('gestion-usuarios/toggle-activo/<int:user_id>/', views.toggle_activo_usuario, name='toggle_activo_usuario'),

    # Panel Administración Menú y Promos (Solo Staff / Admin)
    path('admin-panel/', views.admin_panel, name='admin_panel'),
    path('eliminar-producto/<int:id>/', views.eliminar_producto, name='eliminar_producto'),
    path('toggle-producto/<int:id>/', views.toggle_producto, name='toggle_producto'),
    path('editar-producto/<int:id>/', views.editar_producto, name='editar_producto'),
    path('crear-categoria/', views.crear_categoria, name='crear_categoria'),
    path('editar-categoria/<int:id>/', views.editar_categoria, name='editar_categoria'),
    path('eliminar-categoria/<int:id>/', views.eliminar_categoria, name='eliminar_categoria'),
    path('crear-promocion/', views.crear_promocion, name='crear_promocion'),
    path('toggle-promocion/<int:id>/', views.toggle_promocion, name='toggle_promocion'),
    path('eliminar-promocion/<int:id>/', views.eliminar_promocion, name='eliminar_promocion'),

    # API Chatbot Garzón Virtual con IA
    path('api/chatbot/', views.chatbot_api, name='chatbot_api'),

    # Rutas de tienda y pago
    path('procesar_pago/', views.procesar_pago, name='procesar_pago'),
    path('exito/', views.pago_exitoso, name='exito'),
    path('fallo/', views.pago_fallido, name='fallo'),
    path('pendiente/', views.pago_pendiente, name='pendiente'),

    # Rutas de recepción de pedidos y reportes (Solo Staff / Admin)
    path('panel-pedidos/', views.panel_admin_pedidos, name='panel_admin_pedidos'),
    path('api/pedidos/', views.api_obtener_pedidos, name='api_obtener_pedidos'),
    path('api/pedidos/<int:pedido_id>/estado/', views.cambiar_estado_pedido, name='api_cambiar_estado'),
    path('api/configuracion-local/', views.api_configuracion_local, name='api_configuracion_local'),
    path('reporte-ventas/', views.reporte_ventas, name='reporte_ventas'),
    path('reporte-ventas/exportar/', views.exportar_reporte_excel, name='exportar_reporte_excel'),
]