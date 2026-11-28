# Un inventario con manejo de errores
variable inventario = {"manzanas": 5, "peras": 0}

funcion retirar(producto, cantidad)
  si inventario[producto] < cantidad
    lanzar "No hay suficiente " + producto
  fin
  inventario[producto] = inventario[producto] - cantidad
fin

intentar
  retirar("peras", 2)
capturar error
  mostrar("Error:", error)
fin

mostrar(inventario)
