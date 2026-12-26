// Separate translation unit for the tiled image comparison example.
unsigned pixel_difference(unsigned char current, unsigned char previous) {
    return current > previous ? current - previous : previous - current;
}
