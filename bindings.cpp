#include <avforge/association.hpp>
#include <avforge/camera.hpp>
#include <pybind11/stl.h>
#include <avforge/frame.hpp>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

namespace py = pybind11;
using namespace avforge;

PYBIND11_MODULE(avforge, m) {
    m.def("match_boxes", [](const std::vector<Box>& tracks,
                            const std::vector<Box>& detections) {
        return match_boxes(tracks, detections);
    }, py::call_guard<py::gil_scoped_release>());
    py::class_<CameraFrame, std::shared_ptr<CameraFrame>>(m, "CameraFrame")
        .def(py::init([](py::array image, double time, std::uint64_t seq) {
            if (!image.dtype().is(py::dtype::of<std::uint8_t>()) ||
                image.ndim() != 3 || image.shape(2) != 3 || !image.size() ||
                !(image.flags() & py::array::c_style))
                throw py::value_error("Expected contiguous H x W x 3 uint8 BGR image");
            auto data = static_cast<const std::uint8_t*>(image.data());
            auto width = image.shape(1), height = image.shape(0), count = image.size();
            py::gil_scoped_release release;
            return std::make_shared<CameraFrame>(width, height, time, seq,
                std::vector<std::uint8_t>(data, data + count));
        }), py::arg("image").noconvert(), py::arg("timestamp_s"), py::arg("sequence"))
        .def_readonly("timestamp_s", &CameraFrame::timestamp_s)
        .def_readonly("sequence", &CameraFrame::sequence)
        .def_property_readonly("image", [](py::object owner) {
            const auto& f = owner.cast<const CameraFrame&>();
            py::array_t<std::uint8_t> view(
                {py::ssize_t(f.height), py::ssize_t(f.width), py::ssize_t(3)},
                f.bgr.data(), owner);
            view.attr("setflags")(false);
            return view;
        });

    py::class_<LatestFrame>(m, "LatestFrame")
        .def(py::init<>())
        .def("submit", &LatestFrame::submit, py::call_guard<py::gil_scoped_release>())
        .def("take", &LatestFrame::take, py::call_guard<py::gil_scoped_release>());

#ifdef AVFORGE_V4L2
    using Release = py::call_guard<py::gil_scoped_release>;
    py::class_<Device>(m, "Device")
        .def_readonly("path", &Device::path)
        .def_readonly("name", &Device::name)
        .def_readonly("formats", &Device::formats);
    py::class_<Control>(m, "Control")
        .def_readonly("id", &Control::id)
        .def_readonly("name", &Control::name)
        .def_readonly("minimum", &Control::minimum)
        .def_readonly("maximum", &Control::maximum)
        .def_readonly("step", &Control::step)
        .def_readonly("default_value", &Control::default_value);
    py::class_<Camera>(m, "Camera")
        .def("open", &Camera::open, Release())
        .def("read", &Camera::read, Release())
        .def("close", &Camera::close, Release())
        .def_property_readonly("is_open", py::cpp_function(&Camera::is_open, Release()));
    using Cam = V4L2Camera;
    py::class_<Cam, Camera>(m, "V4L2Camera")
        .def(py::init([](std::string path, unsigned width, unsigned height, unsigned fps) {
            return std::make_unique<Cam>(path, CameraMode{width, height, fps});
        }), py::arg("path") = "/dev/video0", py::arg("width") = 640,
            py::arg("height") = 480, py::arg("fps") = 0)
        .def_static("devices", &Cam::devices, Release())
        .def_property_readonly("width", py::cpp_function(&Cam::width, Release()))
        .def_property_readonly("height", py::cpp_function(&Cam::height, Release()))
        .def_property_readonly("fps", py::cpp_function(&Cam::fps, Release()))
        .def("controls", &Cam::controls, Release())
        .def("get_control", &Cam::get_control, Release())
        .def("set_control", &Cam::set_control, Release());
#endif
}
