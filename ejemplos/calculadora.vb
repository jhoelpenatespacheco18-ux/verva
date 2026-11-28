# Suma los números que escribas. Termina con 'fin' o cuando se cierre la entrada.
variable total = 0
mientras verdadero
  variable linea = entrada("> ")
  si linea == nada
    romper
  fin
  si linea == "fin"
    romper
  fin
  intentar
    total = total + numero(linea)
  capturar error
    mostrar("No es un número:", linea)
  fin
fin
mostrar("Total:", total)
