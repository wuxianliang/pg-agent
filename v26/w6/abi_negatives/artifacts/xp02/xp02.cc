extern "C" {
__attribute__((export_name("step"))) int step_export(int a, int b) { (void)a; (void)b; return 0; }
__attribute__((export_name("cabi_post_step"))) void post_export(int a) { (void)a; }
__attribute__((export_name("cabi_realloc"))) unsigned int realloc_export(unsigned int a, unsigned int b, unsigned int c, unsigned int d) { (void)a; (void)b; (void)c; (void)d; return 0; }
__attribute__((export_name("_initialize"))) void initialize_export(void) {}
}
