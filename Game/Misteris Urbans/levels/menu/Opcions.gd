extends CanvasLayer

onready var opcio_dificultat = $VBoxContainer/OptionButton
onready var slider_volum = $VBoxContainer/HSlider
onready var check_mute = $VBoxContainer/CheckBox

var bus_master = AudioServer.get_bus_index("Master")

var carregant = false

func _ready():
	carregant = true
	opcio_dificultat.clear()
	opcio_dificultat.add_item("Fácil (10 min)", 0)
	opcio_dificultat.add_item("Normal (7 min)", 1)
	opcio_dificultat.add_item("Difícil (5 min)", 2)
	
	opcio_dificultat.select(CaseManager.nivell_dificultat)
	slider_volum.value = db2linear(AudioServer.get_bus_volume_db(bus_master))
	check_mute.pressed = AudioServer.is_bus_mute(bus_master)
	carregant = false
	
func _on_OptionButton_item_selected(index):
	if carregant:
		return
	CaseManager.nivell_dificultat = index
	print("Dificultad cambiada. Tiempo: ", CaseManager.obtenir_temps_missio(), " seg")
	CaseManager.guardar_opcions()

func _on_HSlider_value_changed(value):
	if carregant:
		return
	if value <= 0.01:
		AudioServer.set_bus_mute(bus_master, true)
		check_mute.pressed = true
	else:
		AudioServer.set_bus_mute(bus_master, false)
		check_mute.pressed = false
		AudioServer.set_bus_volume_db(bus_master, linear2db(value))
	CaseManager.guardar_opcions()

func _on_CheckBox_toggled(button_pressed):
	if carregant:
		return
	AudioServer.set_bus_mute(bus_master, button_pressed)
	CaseManager.guardar_opcions()


func _on_ButtonSortir_pressed():
	visible = false
