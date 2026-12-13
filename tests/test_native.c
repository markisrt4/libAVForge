#include "avforge/capture.h"

#include <errno.h>
#include <stdio.h>

int main(void)
{
    avf_session *session = NULL;
    avf_device device = {0};
    avf_frame frame = {0};
    avf_mode request = {.pixel_format = 0x47504a4d}; /* MJPG */
    avf_mode actual = {0};
    char byte = 0;

    if (avf_open("/dev/null/absent", 0, &session) != ENOTDIR || session != NULL) {
        fprintf(stderr, "Opening an invalid path must report ENOTDIR\n");
        return 1;
    }
    if (avf_probe("/dev/null", &device) != ENOTTY) {
        fprintf(stderr, "Probe must reject a non-V4L2 descriptor\n");
        return 1;
    }
    if (avf_open("/dev/null", 1, &session) != 0 || session == NULL)
        return 1;
    const int read_error = avf_read(session, 0, &byte, 1, &frame);
    const int start_error = avf_start(session, &request, &actual);
    avf_close(session);
    avf_close(NULL);
    if (read_error != EINVAL || start_error != EINVAL) {
        fprintf(stderr, "Read before start and an invalid buffer request must fail\n");
        return 1;
    }
    return 0;
}
