#include <avforge/frame.hpp>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

namespace py = pybind11;
using namespace avforge;

PYBIND11_MODULE(avforge, m) {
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
}
