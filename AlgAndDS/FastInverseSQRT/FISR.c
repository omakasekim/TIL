#include <stdio.h>
#include <math.h>
#include <stdint.h>
#include <string.h>

float Q_rsqrt(float number)
{
    int32_t i; // must be 32 bits wide like the float (long is 64 bits on most systems)
    float x2, y;
    const float threehalfs = 1.5F;

    x2 = number * 0.5F;
    y = number;
    memcpy(&i, &y, sizeof i); // evil floating point bit level hacking (memcpy: no aliasing UB)
    i = 0x5F375A86 - (i >> 1); // what the fuck?
    memcpy(&y, &i, sizeof y);
    y = y*(threehalfs - (x2*y*y));// 1st iteration
    y = y * ( threehalfs - ( x2 * y * y ) ); // 2nd iteration, this can be removed

    return y;
}

int main(){
    double ANS = Q_rsqrt(1246212343423423342);
    //double ANS = 1/(sqrt(1246212343423423342));
    printf("%.99lf",ANS);

    return 0;
}