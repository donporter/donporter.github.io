.text
.globl do_task
do_task:			# void do_task(int a, int b) {

  addi	$sp, $sp, -8        	# Set up stack
  sw	$ra, 4($sp)
  sw	$fp, 0($sp)
  addi  $fp, $sp, 4             # Set $fp to the start of do_task's stack frame

  # Your code here	
  # int n, k, result;
  # n = a+b;
  # k = a;

  # result = NchooseK(n, k);
  # print_it(result);

  # result = Fibonacci(b);
  # print_it(result);
	
  
exit_from_do_task: 			# }
  addi	$sp, $fp, 4 		# restore $ra, $fp and $sp
  lw	$ra, 0($fp)
  lw	$fp, -4($fp)
  jr	$ra             	# return from procedure
end_of_do_task:
