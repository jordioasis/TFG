extends CanvasLayer


# Declare member variables here. Examples:
# var a = 2
# var b = "text"
var esta_desactivado = false

# Called when the node enters the scene tree for the first time.
func _ready():
	connectar_i_restaurar($Containersospitosos)


func conectar_texturerects(nodo_actual):
	for hijo in nodo_actual.get_children():
		if hijo is TextureRect:
			# Conectamos pasando el propio TextureRect como argumento
			hijo.connect("gui_input", self, "_on_TextureRect_gui_input", [hijo])
		
		# Si este hijo tiene más hijos dentro, seguimos buscando hacia abajo
		if hijo.get_child_count() > 0:
			conectar_texturerects(hijo)

# Called every frame. 'delta' is the elapsed time since the previous frame.
func _process(_delta):
	if Input.is_action_just_pressed("sospitosos"):
		CaseManager.reanudar_temps()
		get_tree().paused = false
		get_parent().queue_free() # Elimina el CanvasLayer (CapaLibreta) 



func connectar_i_restaurar(nodo_actual):
	for hijo in nodo_actual.get_children():
		if hijo is TextureRect:
			# Generamos un ID único basado en su ruta dentro de Containersospitosos
			var id_unico = str($Containersospitosos.get_path_to(hijo))
			
			# 1. Restauramos su estado visual si ya estaba guardado en el Singleton
			if CaseManager.esta_actiu(id_unico):
				hijo.modulate = Color(0.5, 0.5, 0.5, 0.5)
			else:
				hijo.modulate = Color(1, 1, 1, 1)
			
			# 2. Conectamos pasando tanto el nodo como su ID único
			hijo.connect("gui_input", self, "_on_TextureRect_gui_input", [hijo, id_unico])
		
		if hijo.get_child_count() > 0:
			connectar_i_restaurar(hijo)

func _on_TextureRect_gui_input(event, sospitos_clicat, id_unic):
	if event is InputEventMouseButton and event.button_index == BUTTON_LEFT and event.pressed:
		# Actualizamos el Singleton y obtenemos el nuevo estado
		var actiu = CaseManager.alternar_sospitos(id_unic)
		
		# Aplicamos el color según el estado guardado
		if actiu:
			sospitos_clicat.modulate = Color(0.5, 0.5, 0.5, 0.5)
		else:
			sospitos_clicat.modulate = Color(1, 1, 1, 1)
