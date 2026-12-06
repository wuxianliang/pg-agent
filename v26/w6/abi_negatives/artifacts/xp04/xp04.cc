extern "C" {
__attribute__((export_name("cm32p2||step"))) int step_export(int a, int b) { (void)a; (void)b; return 0; }
__attribute__((export_name("cm32p2||step_post"))) void post_export(int a) { (void)a; }
__attribute__((export_name("cm32p2_realloc"))) unsigned int realloc_export(unsigned int a, unsigned int b, unsigned int c, unsigned int d) { (void)a; (void)b; (void)c; (void)d; return 0; }
__attribute__((export_name("cm32p2_initialize"))) void initialize_export(void) {}
__attribute__((export_name("w6_unexpected_extra_core"))) int unexpected_extra(void) { return 7; }
}
