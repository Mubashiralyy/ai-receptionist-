"""Expose final hidden states from the pinned masked-language ONNX export."""

from .fetch_encoder import CACHE, EXPECTED, checksum


def encoder():
    # Read just the fields we need from the ONNX wire schema. Protobuf preserves
    # the weights, operators, tensor types and other fields during serialization.
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    path = CACHE / "model_quantized.onnx"
    if checksum(path) != EXPECTED["onnx/model_quantized.onnx"]:
        raise ValueError("Unexpected encoder file")
    schema = descriptor_pb2.FileDescriptorProto(name="encoder.proto", syntax="proto2")
    for name, fields in {
        "Node": [("output", 2, None, True)],
        "Value": [("name", 1, None, False)],
        "Graph": [
            ("node", 1, "Node", True),
            ("output", 12, "Value", True),
            ("value_info", 13, "Value", True),
        ],
        "Model": [("graph", 7, "Graph", False)],
    }.items():
        msg = schema.message_type.add(name=name)
        for key, tag, ref, many in fields:
            f = msg.field.add(
                name=key, number=tag, label=3 if many else 1, type=11 if ref else 9
            )
            if ref:
                f.type_name = ref
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    model = message_factory.GetMessageClass(
        pool.FindMessageTypeByName("Model")
    ).FromString(path.read_bytes())
    graph = model.graph
    target = "/distilbert/transformer/layer.5/output_layer_norm/Add_1_output_0"
    last = next(i for i, n in enumerate(graph.node) if target in n.output)
    value = next(v for v in graph.value_info if v.name == target)
    del graph.node[last + 1 :]
    graph.output[0].CopyFrom(value)
    return model.SerializeToString()
