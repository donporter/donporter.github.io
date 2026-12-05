.text
.globl Fibonacci
Fibonacci:
    addi    $sp, $sp, -8        # Make room on stack for saving $ra and $fp
    sw      $ra, 4($sp)         # Save $ra
    sw      $fp, 0($sp)         # Save $fp

    addi    $fp, $sp, 4         # Set $fp to the start of Fibonacci's stack frame

                                # From now on:
                                #     0($fp) --> $ra's saved value
                                #    -4($fp) --> caller's $fp's saved value

    # Your code here 
	
    #int Fibonacci(int i) {
    #  if((i==0) || (i==1))
    #    return i;
    #  else
    #    return Fibonacci(i-1) + Fibonacci(i-2);
    #}
	
	
exit_from_Fibonacci:
    # =============================================================
    # Restore $fp, $ra, and shrink stack back to how we found it,
    #   and return to caller.
    addi    $sp, $fp, 4     # Restore $sp
    lw      $ra, 0($fp)     # Restore $ra
    lw      $fp, -4($fp)    # Restore $fp
    jr	    $ra
end_of_Fibonacci:
