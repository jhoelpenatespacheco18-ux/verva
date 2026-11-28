# Los primeros números de la sucesión de Fibonacci
funcion fibonacci(n)
  si n < 2
    devolver n
  fin
  devolver fibonacci(n - 1) + fibonacci(n - 2)
fin

para cada i en rango(10)
  mostrar(fibonacci(i))
fin
