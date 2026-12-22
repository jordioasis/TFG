extends Area2D

onready var so = $so

func _on_Arealupa_body_entered(body):
	if body.is_in_group("player"):
		get_parent().visible = false
		var nodo = get_tree().current_scene.find_node("IconeLupa", true, false)
		if nodo != null:
			nodo.visible = true
		so.play()
		CaseManager.collected_objects.append("OBJ-02")
		yield(get_tree().create_timer(0.5), "timeout")
		get_parent().queue_free()


