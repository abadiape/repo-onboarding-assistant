from services import Abstraction, Service, Service as RegisteredService, factory

registry = Registry()
container = Container()
unrelated = object()

registry.register(RegisteredService)
registry.register(RegisteredService)
registry.register(missing_provider)
registry.register(factory())
container.bind(Abstraction, Service)
unrelated.add(Service)
